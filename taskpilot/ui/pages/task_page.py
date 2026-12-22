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
        close = QPushButton("关闭")
        close.clicked.connect(self.accept)
        layout.addWidget(close)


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