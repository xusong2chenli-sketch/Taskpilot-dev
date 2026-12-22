"""发送计划页（TP-UI-001 §5.2）：待执行任务/计划时间/执行顺序/状态/暂停停止展示。

安全边界：本页只读展示调度计划，不提供任何绕过发送安全保护的操作；
执行中（sending）与待核验（needs_review）任务不可通过界面改状态重发。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QTableWidget, QHeaderView, QTableWidgetItem)

from ..components.feedback import hint, empty_label, sync_table_empty
from ..components.status_badge import status_label
from ..styles import theme

# 计划页展示的状态集合（可调度 + 暂停/停止 + 在途/核验提示）
PLAN_STATUSES = ("pending", "retry_wait", "paused", "stopped", "sending", "needs_review")


class SchedulePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(theme.SPACING)
        title = QLabel("发送计划")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("按计划时间排序的执行队列 · 只读展示，不提供绕过发送保护的操作")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)
        layout.addWidget(hint("调度器每 5 秒后台扫描到期任务；暂停/停止状态的任务不会被领取。"
                              "执行中与待人工核验任务受发送保护机制约束，不能通过界面强制重发。", "warn"))
        bar = QHBoxLayout()
        refresh = QPushButton("刷新")
        refresh.setProperty("btnKind", "secondary")
        refresh.clicked.connect(self.refresh)
        bar.addWidget(refresh)
        bar.addStretch(1)
        layout.addLayout(bar)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["执行顺序", "任务ID", "外部任务编号", "群名称",
                                              "计划执行时间", "任务状态", "下次重试时间"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        layout.addWidget(self.table, 1)
        self.empty = empty_label("暂无待执行/暂停/停止任务")
        layout.addWidget(self.empty)

    def refresh(self):
        rows = [r for r in self.win.repo.list_all() if r["status"] in PLAN_STATUSES]
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            values = [i + 1, row["id"], row.get("external_task_id") or "-", row["group_name"],
                      row["scheduled_at"], status_label(row["status"]),
                      row.get("next_retry_at") or "-"]
            for j, v in enumerate(values):
                self.table.setItem(i, j, QTableWidgetItem(str(v if v is not None else "")))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        for _c, _w in enumerate((70, 150, 170, 165, 110, 110, 90)):
            self.table.setColumnWidth(_c, _w)
        sync_table_empty(self.table, self.empty, len(rows))