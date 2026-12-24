"""TP-OPS-001 运维面板：诊断 / 备份恢复 / 日志查看（总路线 §89-92）。

入口：设置页「运维诊断…」按钮（或主窗口菜单）。全部为同步短操作，
仅用户显式点击才执行；恢复操作二次确认且恢复前自动生成 pre_restore
安全副本。展示内容一律脱敏（诊断汇总不含密钥/wxid/客户信息）。
"""
import logging

from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                               QPushButton, QListWidget, QListWidgetItem,
                               QMessageBox, QTabWidget, QWidget, QTextEdit,
                               QTableWidget, QTableWidgetItem, QHeaderView,
                               QAbstractItemView)

from ...services.backup_service import BackupService, OpsError
from ...services import ops_service

logger = logging.getLogger(__name__)


class OpsPanelDialog(QDialog):
    def __init__(self, parent, repo, scheduler_status=None):
        super().__init__(parent)
        self.setWindowTitle("运维诊断（备份 · 恢复 · 日志 · 状态）")
        self.resize(860, 620)
        self.repo = repo
        if scheduler_status is None:
            win = getattr(parent, "win", parent)
            scheduler = getattr(win, "scheduler", None)
            if scheduler is not None:
                from ...services.scheduler_status import SchedulerStatusService
                scheduler_status = SchedulerStatusService(scheduler, repo)
        self.scheduler_status = scheduler_status
        self.backup = BackupService(db_path=repo.db.path)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs, 1)
        tabs.addTab(self._build_diag_tab(), "运行诊断")
        tabs.addTab(self._build_backup_tab(), "备份与恢复")
        tabs.addTab(self._build_log_tab(), "运行日志")
        close = QPushButton("关闭")
        close.clicked.connect(self.accept)
        layout.addWidget(close)
        self._refresh_diag()
        self._refresh_backups()

    # ---------------- 诊断页 ----------------
    def _build_diag_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        bar = QHBoxLayout()
        refresh = QPushButton("刷新诊断")
        refresh.clicked.connect(self._refresh_diag)
        bar.addWidget(refresh)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.diag_text = QTextEdit()
        self.diag_text.setReadOnly(True)
        lay.addWidget(self.diag_text, 1)
        return w

    def _refresh_diag(self):
        diag = ops_service.collect_diagnostics(
            repo=self.repo, backup_service=self.backup,
            scheduler_status=self.scheduler_status)
        warns = ops_service.startup_self_check(db_path=self.repo.db.path)
        lines = [
            f"生成时间：{diag['generated_at']}",
            f"软件版本：TaskPilot {diag['app_version']} · Python {diag['python']} · {diag['platform']}",
            "", "[自检告警]",
            *([f"- {x}" for x in warns] if warns else ["- 无（数据库/目录/磁盘均正常）"]),
            "", "[数据库]",
        ]
        db = diag.get("db", {})
        if db:
            lines.append(f"- 路径：{db.get('path', '?')}（存在={db.get('exists')}）")
            if db.get("exists"):
                lines.append(f"- 大小：{db.get('size_bytes', 0)} 字节 · "
                             f"结构版本 v{db.get('schema_version', '?')} · "
                             f"quick_check={db.get('quick_check', '?')}")
                c = db.get("counts") or {}
                lines.append(f"- 数据量：任务 {c.get('tasks', '?')} · "
                             f"通知 {c.get('notifications', '?')} · "
                             f"执行记录 {c.get('send_executions', '?')}")
        disk = diag.get("disk", {})
        lines += ["", "[磁盘]",
                  f"- 总计 {disk.get('total_mb', '?')} MB · 可用 {disk.get('free_mb', '?')} MB"
                  if "error" not in disk else f"- 读取失败：{disk['error']}",
                  "", "[日志]",
                  f"- 目录：{diag.get('logs', {}).get('dir', '?')} · "
                  f"轮转策略：{diag.get('logs', {}).get('rotation', '?')}"]
        for f in (diag.get("logs", {}).get("files") or [])[:5]:
            lines.append(f"  · {f['name']}（{f['size_bytes']} 字节，{f['mtime']}）")
        bk = diag.get("backups", {})
        lines += ["", "[备份]",
                  f"- 目录：{bk.get('dir', '?')} · 有效备份 {bk.get('count', 0)} 份"]
        newest = bk.get("newest")
        if newest:
            lines.append(f"- 最近：{newest['name']}（{newest['size_bytes']} 字节，"
                         f"{newest['created_at']}，SHA 前缀 {newest['sha256_prefix']}）")
        up = diag.get("update", {})
        lines += ["", "[更新检查]", f"- {up.get('state', '?')}：{up.get('detail', '')}"]
        sch = diag.get("scheduler") or {}
        if sch:
            lines += ["", "[调度引擎]"]
            lines += [f"- {k}：{v}" for k, v in sch.items()]
        self.diag_text.setPlainText("\n".join(lines))

    # ---------------- 备份页 ----------------
    def _build_backup_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("备份目录由程序管理；恢复前自动创建 pre_restore 安全副本。"
                             "超出保留数量的旧备份文件会被轮转删除（清单记录保留）。"))
        self.backup_table = QTableWidget(0, 4)
        self.backup_table.setHorizontalHeaderLabels(["名称", "时间", "大小(KB)", "状态"])
        self.backup_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.Stretch)
        self.backup_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.backup_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.backup_table.setSelectionMode(QAbstractItemView.SingleSelection)
        lay.addWidget(self.backup_table, 1)
        bar = QHBoxLayout()
        for text, slot in (
                ("立即备份", self._on_backup),
                ("校验所选", self._on_verify),
                ("恢复所选…", self._on_restore),
                ("刷新列表", self._refresh_backups)):
            b = QPushButton(text)
            if text != "立即备份":
                b.setProperty("btnKind", "secondary")
            b.clicked.connect(slot)
            bar.addWidget(b)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.backup_status = QLabel("")
        self.backup_status.setWordWrap(True)
        lay.addWidget(self.backup_status)
        return w

    def _refresh_backups(self):
        items = self.backup.list_backups(include_pruned=False)
        self.backup_table.setRowCount(len(items))
        for i, rec in enumerate(items):
            for j, val in enumerate((rec["name"], rec["created_at"],
                                     str(round((rec.get("size_bytes") or 0) / 1024)),
                                     rec.get("status", "ok"))):
                self.backup_table.setItem(i, j, QTableWidgetItem(val))
        self.backup_table.resizeColumnToContents(3)

    def _selected_backup(self):
        row = self.backup_table.currentRow()
        if row < 0:
            return None
        return self.backup_table.item(row, 0).text()

    def _on_backup(self):
        try:
            rec = self.backup.create_backup(label="manual")
            self.backup_status.setText(
                f"备份完成：{rec['name']}（{rec['size_bytes']} 字节，"
                f"SHA256 前缀 {rec['sha256'][:16]}…）")
            self._refresh_backups()
        except OpsError as e:
            QMessageBox.warning(self, "备份失败", str(e))

    def _on_verify(self):
        name = self._selected_backup()
        if not name:
            QMessageBox.information(self, "校验备份", "请先在列表中选择一份备份。")
            return
        ok, detail = self.backup.verify_backup(name)
        (QMessageBox.information if ok else QMessageBox.warning)(
            self, "校验结果", f"{name}：{detail}")

    def _on_restore(self):
        name = self._selected_backup()
        if not name:
            QMessageBox.information(self, "恢复备份", "请先在列表中选择一份备份。")
            return
        if QMessageBox.question(
                self, "确认恢复",
                f"将用备份 {name} 覆盖当前数据库！\n"
                "恢复前程序会自动创建当前库的安全副本（pre_restore）。\n"
                "恢复后请重启程序以确保内存状态一致。确认继续？") != QMessageBox.Yes:
            return
        try:
            result = self.backup.restore_backup(name)
            pre = result.get("pre_restore_backup")
            QMessageBox.information(
                self, "恢复完成",
                f"已从 {name} 恢复并通过完整性校验。\n"
                f"当前库恢复前副本：{pre or '（此前无数据库文件）'}\n"
                "建议立即重启 TaskPilot。")
        except OpsError as e:
            QMessageBox.critical(self, "恢复失败", str(e))

    # ---------------- 日志页 ----------------
    def _build_log_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        bar = QHBoxLayout()
        refresh = QPushButton("刷新日志尾部")
        refresh.clicked.connect(self._refresh_log)
        bar.addWidget(refresh)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        lay.addWidget(self.log_text, 1)
        lay.addWidget(QLabel("提示：日志已落盘脱敏（凭据/手机号/邮箱/IP 打码），"
                             "滚动策略见运行诊断页。"))
        self._refresh_log()
        return w

    def _refresh_log(self):
        text, note = ops_service.read_log_tail(lines=300)
        self.log_text.setPlainText((text or "（日志为空）") + f"\n\n—— {note}")
