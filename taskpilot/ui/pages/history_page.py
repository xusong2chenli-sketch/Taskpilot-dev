"""发送记录页（TP-UI-001 §5.5）：任务编号/群名/消息摘要/发送时间/结果/错误原因/执行记录编号。

支持查询与筛选；全部为模拟发送记录（明确标注）。执行记录详情复用既有 ExecutionLogDialog。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QLineEdit, QComboBox, QTableWidget, QHeaderView, QTableWidgetItem, QMessageBox)

from ..components.feedback import hint, empty_label, sync_table_empty
from ..styles import theme


class HistoryPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(theme.SPACING)
        title = QLabel("发送记录")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("发送日志查询 · 当前全部为模拟发送记录（未真实发送企业微信消息）")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)
        layout.addWidget(hint("所有记录均为模拟发送结果；「执行记录编号」关联唯一执行记录（幂等防重）。"
                              "真实发送功能尚未实现。", "warn"))
        bar = QHBoxLayout()
        bar.addWidget(QLabel("关键词"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("按任务ID/群名称/详情模糊搜索")
        self.search.textChanged.connect(lambda _=None: self.refresh())
        bar.addWidget(self.search, 1)
        bar.addWidget(QLabel("结果筛选"))
        self.result_filter = QComboBox()
        self.result_filter.addItem("全部", None)
        self.result_filter.addItem("成功", True)
        self.result_filter.addItem("失败", False)
        self.result_filter.currentIndexChanged.connect(lambda _=None: self.refresh())
        bar.addWidget(self.result_filter)
        refresh = QPushButton("刷新")
        refresh.setProperty("btnKind", "secondary")
        refresh.clicked.connect(self.refresh)
        bar.addWidget(refresh)
        detail = QPushButton("查看执行记录")
        detail.setProperty("btnKind", "secondary")
        detail.clicked.connect(self.show_execution)
        bar.addWidget(detail)
        layout.addLayout(bar)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["日志ID", "任务编号", "群名称", "消息摘要", "发送时间",
                                              "执行结果", "详情/错误原因", "执行记录编号"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        layout.addWidget(self.table, 1)
        self.empty = empty_label("暂无发送记录")
        layout.addWidget(self.empty)

    def refresh(self):
        logs = self.win.repo.search_send_logs(keyword=self.search.text().strip(),
                                              success=self.result_filter.currentData())
        self.table.setRowCount(len(logs))
        for i, log in enumerate(logs):
            message = log.get("task_message") or ""
            summary = message[:30] + ("…" if len(message) > 30 else "")
            values = [log["id"], log["task_id"] if log["task_id"] is not None else "-",
                      log.get("task_group") or "-（任务已删除）", summary or "-",
                      log["created_at"], "成功（模拟）" if log["success"] else "失败",
                      log["detail"], log.get("execution_id") if log.get("execution_id") is not None else "-"]
            for j, v in enumerate(values):
                self.table.setItem(i, j, QTableWidgetItem(str(v if v is not None else "")))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        for _c, _w in enumerate((70, 90, 150, 260, 165, 120, 200, 110)):
            self.table.setColumnWidth(_c, _w)
        sync_table_empty(self.table, self.empty, len(logs))

    def selected_task_id(self):
        r = self.table.currentRow()
        if r < 0:
            return None
        item = self.table.item(r, 1)
        if not item or item.text() in ("-", ""):
            return None
        return int(item.text())

    def show_execution(self):
        tid = self.selected_task_id()
        if not tid:
            QMessageBox.information(self, "请先选择", "请先选中一条发送记录（任务已删除的记录无执行详情）。")
            return
        from ..main_window import ExecutionLogDialog
        ExecutionLogDialog(self, self.win.repo, tid).exec()