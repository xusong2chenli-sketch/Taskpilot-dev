"""发送记录页（TP-UI-001 §5.5）：任务编号/群名/消息摘要/发送时间/结果/错误原因/执行记录编号。

支持查询与筛选；全部为模拟发送记录（明确标注）。执行记录详情复用既有 ExecutionLogDialog。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QLineEdit, QComboBox, QTableWidget, QHeaderView, QTableWidgetItem, QMessageBox, QFrame)

from ..components.feedback import hint, empty_label, sync_table_empty, report_error
from ..components.page_header import PageHeader
from ..styles import theme


def _card_frame(title_text):
    """TP-UI-STD-002：蓝底白字标题栏 + CARD_BG 内容区。"""
    frame = QFrame()
    frame.setObjectName("Card")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    header = QFrame()
    header.setObjectName("CardBlueHeader")
    header.setFixedHeight(36)
    hl = QHBoxLayout(header)
    hl.setContentsMargins(14, 0, 14, 0)
    title = QLabel(title_text)
    title.setObjectName("CardHeaderWhite")
    hl.addWidget(title)
    outer.addWidget(header)
    body = QWidget()
    body.setObjectName("CardBody")
    lay = QVBoxLayout(body)
    lay.setContentsMargins(12, 10, 12, 10)
    lay.setSpacing(6)
    outer.addWidget(body, 1)
    return frame, lay


class HistoryPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 8)
        layout.setSpacing(theme.SPACING)
        header = PageHeader("发送记录", "发送日志查询 · 模拟/真实发送记录如实标注（未开启真实发送时全部为模拟）")
        layout.addWidget(header)
        layout.addWidget(hint("每条记录按实际发送方式如实标注「模拟」或真实结果；「执行记录编号」关联唯一"
                              "执行记录（幂等防重）。真实发送需在系统设置开启，开启后新记录不再标注模拟。", "warn"))
        card, cl = _card_frame("发送记录列表")
        bar = QHBoxLayout()
        bar.addWidget(QLabel("关键词"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("按任务ID/外部编号/群名称/详情模糊搜索")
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
        task_detail = QPushButton("查看任务详情")
        task_detail.setProperty("btnKind", "secondary")
        task_detail.clicked.connect(self.show_task_detail)
        bar.addWidget(task_detail)
        cl.addLayout(bar)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["日志ID", "任务编号", "群名称", "消息摘要", "发送时间",
                                              "执行结果", "详情/错误原因", "执行记录编号"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.doubleClicked.connect(lambda _=None: self.show_task_detail())
        self.table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        cl.addWidget(self.table, 1)
        layout.addWidget(card, 1)
        self.empty = empty_label("暂无发送记录")
        layout.addWidget(self.empty)

    def refresh(self):
        try:
            self._refresh_impl()
        except Exception as exc:  # TP-UI-002-08：查询失败不崩溃，统一提示
            report_error(self, "发送记录加载失败", exc)

    def _refresh_impl(self):
        logs = self.win.repo.search_send_logs(keyword=self.search.text().strip(),
                                              success=self.result_filter.currentData())
        self.table.setRowCount(len(logs))
        for i, log in enumerate(logs):
            message = log.get("task_message") or ""
            summary = message[:30] + ("…" if len(message) > 30 else "")
            # TP-UI-002-05：按 simulated 标识如实标注（旧日志缺省视为模拟；
            # 真实发送尚未实现，不得把模拟结果显示为真实发送成功）
            simulated = bool(log.get("simulated", 1))
            if log["success"]:
                result_text = "成功（模拟）" if simulated else "成功"
            else:
                result_text = "失败（模拟）" if simulated else "失败"
            values = [log["id"], log["task_id"] if log["task_id"] is not None else "-",
                      log.get("task_group") or "-（任务已删除）", summary or "-",
                      log["created_at"], result_text,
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

    def show_task_detail(self):
        """TP-UI-002-05：查看对应任务详情（主窗口统一入口，含不存在提示）。"""
        tid = self.selected_task_id()
        if not tid:
            QMessageBox.information(self, "请先选择", "请先选中一条发送记录（任务已删除的记录无任务详情）。")
            return
        self.win.show_task_detail(tid)