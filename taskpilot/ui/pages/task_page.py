"""任务管理页（TP-UI-001 §5.1）：列表/搜索/状态筛选/时间筛选/详情。

表格与筛选控件由 MainWindow 创建（保持既有属性与测试兼容），本页负责组装布局；
时间筛选与详情为本轮新增。显示名称 = API编号_任务标题（不替代外部唯一编号）。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QDialog, QFormLayout, QTextEdit, QDateTimeEdit, QMessageBox)
from PySide6.QtCore import QDateTime, Qt

from ...models import task_display_name
from ..components.feedback import hint, empty_label, sync_table_empty, report_error
from ..components.status_badge import status_label
from ..styles import theme


class TaskDetailDialog(QDialog):
    """任务详情（只读）：外部编号/wxid/群名/消息/同步来源与时间/状态/错误原因。"""

    def __init__(self, parent, row: dict):
        super().__init__(parent)
        self.setWindowTitle(f"任务详情（ID {row['id']}）")
        self.resize(560, 520)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        display = task_display_name(row.get("external_task_id"), row.get("title")) or "-"
        fields = [("显示名称", display),
                  ("外部任务编号", row.get("external_task_id") or "-（本地任务）"),
                  ("任务标题", row.get("title") or "-"),
                  ("节点 wxid", row["wxid"]),
                  ("群名称", row["group_name"]),
                  ("计划时间", row["scheduled_at"]),
                  ("当前状态", status_label(row["status"])),
                  ("外部状态", row.get("external_status") or "-"),
                  ("任务来源", row.get("source") or "-"),
                  ("创建时间", row.get("created_at") or "-"),
                  ("同步时间", row.get("synced_at") or "-"),
                  ("同步错误", row.get("sync_error") or "无"),
                  ("重试次数", row.get("retry_count", 0)),
                  ("最近错误/核验原因", row.get("review_reason") or row.get("last_error") or "无")]
        for label, value in fields:
            lab = QLabel(str(value))
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(lab.textInteractionFlags() | Qt.TextSelectableByMouse)
            form.addRow(label, lab)
        layout.addLayout(form)
        layout.addWidget(QLabel("消息内容"))
        message = QTextEdit()
        message.setPlainText(row.get("message") or "")
        message.setReadOnly(True)
        layout.addWidget(message, 1)
        # ---- TP-API-001-R1：职位消息预览（真实只读；仅外部任务提供入口） ----
        self.row = row
        self._win_ref = parent if hasattr(parent, "submit_platform_query") else getattr(parent, "win", None)
        self.job_btn = None
        if row.get("external_task_id") and self._win_ref is not None:
            self.job_btn = QPushButton("生成职位消息预览（真实只读，不发送）")
            self.job_btn.setProperty("btnKind", "secondary")
            self.job_btn.clicked.connect(self._build_job_preview)
            layout.addWidget(self.job_btn)
        close = QPushButton("关闭")
        close.clicked.connect(self.accept)
        layout.addWidget(close)

    # ---- TP-API-001-R1：职位消息预览 ----
    def _build_job_preview(self):
        """任务详情 → 解析职位 ID → /job/info → 链接 → 消息（全程后台只读）。"""
        win = self._win_ref
        config = win.api_config.get_config()
        if config.get("api_mode") != "real" or not config.get("base_url") or not config.get("api_key"):
            QMessageBox.information(
                self, "职位消息预览",
                "职位消息预览需要真实平台只读接口（/wxb-task/detail 与 /job/info）。\n"
                "请先在“平台数据同步”页切换到真实平台并保存 API 地址与 API Key。\n"
                "模拟平台无职位接口，不生成模拟职位内容冒充真实数据。")
            return
        ext_id = self.row.get("external_task_id")
        from ...adapters.real_api_adapter import HnwbReadonlyClient
        from ...services.job_info_service import JobInfoService
        client = HnwbReadonlyClient(config["base_url"], config["api_key"], timeout=10.0)
        repo = win.repo

        def _query():
            payload = client.task_detail(ext_id)
            detail = payload.get("data") if isinstance(payload.get("data"), dict) else payload
            service = JobInfoService(client=client, simulated=False, repo=repo)
            outcome = service.build_task_message(detail)
            outcome["jobs"] = [j.to_dict() for j in outcome.get("jobs") or []]
            return outcome

        self.job_btn.setEnabled(False)
        if not win.submit_platform_query(_query, self._on_job_preview_done):
            self.job_btn.setEnabled(True)

    def _on_job_preview_done(self, result):
        if self.job_btn is not None:
            self.job_btn.setEnabled(True)
        dlg = QDialog(self)
        dlg.setWindowTitle("职位消息预览（只读生成，真实发送仍禁用）")
        dlg.resize(620, 560)
        lay = QVBoxLayout(dlg)
        if result.get("ok"):
            lay.addWidget(hint("以下为按模板生成的职位群消息文本预览：仅生成文本，"
                               "真实企微发送仍禁用；职位信息与详情链接分别列出于下方。", "info"))
            text = QTextEdit()
            text.setPlainText(result.get("message") or "")
            text.setReadOnly(True)
            lay.addWidget(text, 1)
            urls = result.get("detail_urls") or {}
            info = QLabel("职位 ID：" + "、".join(result.get("job_ids") or []) + "\n"
                          + "\n".join(f"详情链接（{jid}）：{url}" for jid, url in urls.items()))
            info.setWordWrap(True)
            info.setTextInteractionFlags(info.textInteractionFlags() | Qt.TextSelectableByMouse)
            lay.addWidget(info)
        else:
            lay.addWidget(hint("职位消息生成失败：未产出消息文本（不生成虚假职位内容）。"
                               "失败原因如下：", "error"))
            errors = list(result.get("errors") or [])
            if result.get("message"):
                errors.insert(0, str(result["message"]))
            text = QTextEdit()
            text.setPlainText("\n".join(errors) or "未知错误")
            text.setReadOnly(True)
            lay.addWidget(text, 1)
            if result.get("job_ids"):
                lay.addWidget(QLabel("已解析到的职位 ID：" + "、".join(result["job_ids"])))
        btn = QPushButton("关闭")
        btn.clicked.connect(dlg.accept)
        lay.addWidget(btn)
        dlg.exec()


class TaskPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(theme.SPACING)
        title = QLabel("任务管理")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("任务列表 · 搜索与筛选 · 显示名称采用「API编号_任务标题」")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)

        # 操作按钮行（槽函数全部为 MainWindow 既有方法，行为不变）
        bar = QHBoxLayout()
        for label, slot, kind in [("新增任务", win.add_task, None),
                                  ("编辑任务", win.edit_task, "secondary"),
                                  ("任务详情", self.show_detail, "secondary"),
                                  ("删除任务", win.delete_task, "danger"),
                                  ("刷新", win.refresh, "secondary")]:
            b = QPushButton(label)
            if kind:
                b.setProperty("btnKind", kind)
            b.clicked.connect(slot)
            bar.addWidget(b)
        bar.addStretch(1)
        layout.addLayout(bar)

        # 既有筛选控件（MainWindow 创建，属性/信号不变）
        filter_bar = QHBoxLayout()
        filter_bar.addWidget(QLabel("状态筛选"))
        filter_bar.addWidget(win.status_filter)
        filter_bar.addWidget(QLabel("群名称"))
        filter_bar.addWidget(win.group_search)
        filter_bar.addWidget(QLabel("wxid"))
        filter_bar.addWidget(win.wxid_search)
        filter_bar.addWidget(QLabel("标题/外部编号"))
        filter_bar.addWidget(win.external_search)
        layout.addLayout(filter_bar)

        # 时间筛选（TP-UI-001 新增，按计划时间范围过滤，仅界面层不改服务）
        time_bar = QHBoxLayout()
        self.time_enabled = QPushButton("启用时间筛选")
        self.time_enabled.setCheckable(True)
        self.time_enabled.setProperty("btnKind", "secondary")
        self.time_enabled.toggled.connect(self._on_time_toggled)
        time_bar.addWidget(self.time_enabled)
        time_bar.addWidget(QLabel("从"))
        self.time_from = QDateTimeEdit(QDateTime.currentDateTime().addDays(-7))
        self.time_from.setCalendarPopup(True)
        self.time_from.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.time_from.setEnabled(False)
        time_bar.addWidget(self.time_from)
        time_bar.addWidget(QLabel("至"))
        self.time_to = QDateTimeEdit(QDateTime.currentDateTime().addDays(1))
        self.time_to.setCalendarPopup(True)
        self.time_to.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.time_to.setEnabled(False)
        time_bar.addWidget(self.time_to)
        self.time_from.dateTimeChanged.connect(lambda _=None: win.refresh())
        self.time_to.dateTimeChanged.connect(lambda _=None: win.refresh())
        time_bar.addStretch(1)
        layout.addLayout(time_bar)

        layout.addWidget(win.table, 1)
        self.empty = empty_label("暂无符合条件的任务")
        layout.addWidget(self.empty)
        layout.addWidget(win.sync_status)
        layout.addWidget(win.schedule_status)
        win.table.doubleClicked.connect(lambda _=None: self.show_detail())

    def refresh(self):
        """页面切换统一入口：复用 MainWindow.refresh（不新建线程/连接）。"""
        self.win.refresh()

    def _on_time_toggled(self, checked: bool):
        self.time_from.setEnabled(checked)
        self.time_to.setEnabled(checked)
        self.win.refresh()

    def time_range(self):
        """启用时返回 (from_iso, to_iso)，否则 None。MainWindow.refresh 调用。"""
        if not self.time_enabled.isChecked():
            return None
        fmt = "yyyy-MM-ddTHH:mm:ss"
        return (self.time_from.dateTime().toString(fmt), self.time_to.dateTime().toString(fmt))

    def update_empty(self, shown_count: int):
        sync_table_empty(self.win.table, self.empty, shown_count)

    def show_detail(self):
        tid = self.win.selected_id()
        if not tid:
            QMessageBox.information(self, "请先选择", "请先在任务列表中选中一条任务。")
            return
        try:
            row = self.win.repo.get(tid)
            if row is None:
                QMessageBox.warning(self, "无法查看", "任务不存在或已被删除")
                self.win.refresh()
                return
            TaskDetailDialog(self, row).exec()
        except Exception as exc:  # TP-UI-002-08：详情加载失败不崩溃
            report_error(self, "任务详情加载失败", exc)