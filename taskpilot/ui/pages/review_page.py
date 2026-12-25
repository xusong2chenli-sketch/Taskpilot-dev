"""人工核验页（TP-UI-001 §5.6）。

展示：任务编号/原执行记录/核验状态/不确定原因/执行者信息/核验操作记录。
安全边界（必须遵守）：心跳超时 ≠ 原发送线程已停止；本页所有核验操作
均走 ReviewService（含 _reject_if_executor_alive 存活守卫），绝不绕过
发送保护、绝不凭心跳失联释放保护允许重新入队。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QTableWidget, QHeaderView, QTableWidgetItem, QInputDialog, QMessageBox,
                               QFrame, QScrollArea, QGridLayout)
from PySide6.QtCore import Qt

from ...services.review_service import ReviewService
from ..components.feedback import hint, empty_label, sync_table_empty, report_error
from ..components.page_header import PageHeader
from .task_page import TaskDetailDialog
from ..styles import theme


def _card_frame(title_text, body_spacing=10, body_margins=(16, 12, 16, 14)):
    frame = QFrame()
    frame.setObjectName("Card")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    header = QFrame()
    header.setObjectName("CardBlueHeader")
    header.setFixedHeight(38)
    hl = QHBoxLayout(header)
    hl.setContentsMargins(14, 0, 14, 0)
    title = QLabel(title_text)
    title.setObjectName("CardHeaderWhite")
    hl.addWidget(title)
    outer.addWidget(header)
    body = QWidget()
    body.setObjectName("CardBody")
    lay = QVBoxLayout(body)
    lay.setContentsMargins(*body_margins)
    lay.setSpacing(body_spacing)
    outer.addWidget(body, 1)
    return frame, lay


class ReviewPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.review = ReviewService(win.repo)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = PageHeader("人工核验", "发送结果不确定任务的人工处理 · 调度器不会自动重发")
        layout.addWidget(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll_w = QWidget()
        grid = QGridLayout(scroll_w)
        grid.setContentsMargins(16, 12, 16, 8)
        grid.setHorizontalSpacing(theme.SPACING)
        grid.setVerticalSpacing(theme.SPACING)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        scroll.setWidget(scroll_w)
        layout.addWidget(scroll, 1)

        # 顶部提示（跨两列）
        grid.addWidget(hint("以下任务的实际发送结果无法确认（执行超时/异常中断/节点修改等待超时）。"
                              "心跳超时不代表原发送线程已停止：执行者仍存活时核验操作会被安全拒绝。"
                              "宁可等待核验，也不冒险重复发送企业微信消息。", "warn"), 0, 0, 1, 2)

        # 左列：待人工核验任务
        task_card, task_lay = _card_frame("待人工核验任务")
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["任务ID", "外部任务编号", "原执行记录ID", "节点wxid",
                                              "群名称", "最近执行时间", "不确定原因", "核验状态"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        task_lay.addWidget(self.table, 1)
        self.empty = empty_label("暂无待人工核验任务")
        task_lay.addWidget(self.empty)
        grid.addWidget(task_card, 1, 0, Qt.AlignTop)

        # 右列：核验操作记录
        log_card, log_lay = _card_frame("核验操作记录（全部任务，含时间/操作/结果/原因，追加式不删除）")
        self.log_table = QTableWidget(0, 6)
        self.log_table.setHorizontalHeaderLabels(["核验ID", "任务ID", "操作", "结果", "原因", "时间"])
        self.log_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.log_table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        log_lay.addWidget(self.log_table)
        self.log_empty = empty_label("暂无核验操作记录")
        log_lay.addWidget(self.log_empty)
        grid.addWidget(log_card, 1, 1, Qt.AlignTop)

        # 操作栏（跨两列）
        bar = QHBoxLayout()
        # TP-UI-002：核验按钮引用（操作期间禁用防重复核验）+ 任务详情入口
        self.confirm_sent_btn = None
        self.confirm_not_sent_btn = None
        for label, slot, kind in [("确认已发送", self.confirm_sent, None),
                                  ("确认未发送并重新入队", self.confirm_not_sent, "danger"),
                                  ("任务详情", self.show_task_detail, "secondary"),
                                  ("查看执行/核验记录", self.view_logs, "secondary"),
                                  ("待核验任务", self.open_dialog, "secondary"),
                                  ("刷新", self.refresh, "secondary")]:
            b = QPushButton(label)
            if kind:
                b.setProperty("btnKind", kind)
            b.clicked.connect(slot)
            bar.addWidget(b)
            if label == "确认已发送":
                self.confirm_sent_btn = b
            elif label == "确认未发送并重新入队":
                self.confirm_not_sent_btn = b
        bar.addStretch(1)
        grid.addLayout(bar, 2, 0, 1, 2)
        grid.setRowStretch(3, 1)

    def refresh(self):
        try:
            self._refresh_impl()
        except Exception as exc:  # TP-UI-002-08：加载失败不崩溃，统一提示
            report_error(self, "待核验列表加载失败", exc)

    def _set_review_actions_enabled(self, enabled: bool):
        """TP-UI-002：防重复核验——服务调用期间禁用两个核验按钮。"""
        for b in (self.confirm_sent_btn, self.confirm_not_sent_btn):
            if b is not None:
                b.setEnabled(enabled)

    def _refresh_impl(self):
        rows = self.review.list_pending()
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            reason = row.get("review_reason") or row.get("last_error") or ""
            values = [row["id"], row.get("external_task_id") or "-",
                      row.get("last_execution_id") if row.get("last_execution_id") is not None else "-",
                      row["wxid"], row["group_name"], row.get("last_execution_at") or "-",
                      reason, "待人工核验"]
            for j, v in enumerate(values):
                self.table.setItem(i, j, QTableWidgetItem(str(v if v is not None else "")))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        for _c, _w in enumerate((70, 150, 110, 130, 140, 165, 240, 110)):
            self.table.setColumnWidth(_c, _w)
        sync_table_empty(self.table, self.empty, len(rows))
        logs = self.win.repo.list_review_logs()[-50:]
        logs.reverse()
        action_labels = {"confirm_sent": "确认已发送", "confirm_not_sent": "确认未发送并重新入队"}
        self.log_table.setRowCount(len(logs))
        for i, r in enumerate(logs):
            values = [r["id"], r["task_id"], action_labels.get(r["action"], r["action"]),
                      r["result"], r["reason"], r["created_at"]]
            for j, v in enumerate(values):
                self.log_table.setItem(i, j, QTableWidgetItem(str(v if v is not None else "")))
        self.log_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.log_table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        for _c, _w in enumerate((70, 70, 190, 110, 260, 165)):
            self.log_table.setColumnWidth(_c, _w)
        sync_table_empty(self.log_table, self.log_empty, len(logs))

    def selected_id(self):
        r = self.table.currentRow()
        return int(self.table.item(r, 0).text()) if r >= 0 and self.table.item(r, 0) else None

    def _ask_reason(self, title, prompt):
        reason, ok = QInputDialog.getText(self, title, prompt)
        if not ok:
            return None
        reason = reason.strip()
        if not reason:
            QMessageBox.warning(self, "原因必填", "核验原因不能为空：请填写核实依据（将写入核验日志）。")
            return None
        return reason

    def confirm_sent(self):
        tid = self.selected_id()
        if not tid:
            QMessageBox.information(self, "请先选择", "请先选中一条待核验任务。")
            return
        if QMessageBox.question(self, "二次确认：确认已发送",
                                f"确定任务 {tid} 的消息【已经发送成功】吗？\n\n"
                                "确认后记录成功结果（终态），程序不会再发送该任务。\n"
                                "请务必先在企业微信客户端核实消息确实已发出。",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        reason = self._ask_reason("确认已发送", "请填写核验原因（例如：已在企业微信客户端看到该消息）：")
        if reason is None:
            return
        self._set_review_actions_enabled(False)  # TP-UI-002：防重复核验
        try:
            ok = self.review.confirm_sent(tid, reason)
            if ok:
                QMessageBox.information(self, "核验完成", f"任务 {tid} 已确认发送成功，记录终态，不再重发。")
            else:
                QMessageBox.warning(self, "状态已变化", f"任务 {tid} 已不处于待核验状态（可能已被处理），请刷新。")
            self.refresh()
            self.win.refresh()
        except Exception as e:
            QMessageBox.warning(self, "核验被安全拒绝或失败",
                                f"{e}\n\n提示：执行者仍存活（心跳新鲜）时不允许核验放行，这是发送保护机制，请稍后再试。")
        finally:
            self._set_review_actions_enabled(True)

    def confirm_not_sent(self):
        tid = self.selected_id()
        if not tid:
            QMessageBox.information(self, "请先选择", "请先选中一条待核验任务。")
            return
        if QMessageBox.question(self, "二次确认：确认未发送",
                                f"确定任务 {tid} 的消息【没有发送出去】吗？\n\n"
                                "确认后任务重新入队，将按正常调度再次执行（仍须与本机节点 wxid 精确匹配）。\n"
                                "请务必先在企业微信客户端核实消息确实未发出，避免重复发送。\n"
                                "注意：心跳超时不等于原发送线程已停止，执行者仍存活时本操作会被安全拒绝。",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        reason = self._ask_reason("确认未发送", "请填写核验原因（例如：已在企业微信客户端确认无该消息）：")
        if reason is None:
            return
        self._set_review_actions_enabled(False)  # TP-UI-002：防重复核验
        try:
            ok = self.review.confirm_not_sent(tid, reason)
            if ok:
                QMessageBox.information(self, "核验完成", f"任务 {tid} 已确认未发送，重新入队等待执行。")
            else:
                QMessageBox.warning(self, "状态已变化", f"任务 {tid} 已不处于待核验状态（可能已被处理），请刷新。")
            self.refresh()
            self.win.refresh()
        except Exception as e:
            QMessageBox.warning(self, "核验被安全拒绝或失败",
                                f"{e}\n\n提示：执行者仍存活（心跳新鲜）时不允许重新入队，这是发送保护机制，请稍后再试。")
        finally:
            self._set_review_actions_enabled(True)

    def show_task_detail(self):
        """TP-UI-002-06：查看待核验任务详情（只读，不影响核验状态）。"""
        tid = self.selected_id()
        if not tid:
            QMessageBox.information(self, "请先选择", "请先选中一条待核验任务。")
            return
        try:
            row = self.win.repo.get(tid)
            if row is None:
                QMessageBox.warning(self, "无法查看", "任务不存在或已被删除")
                self.refresh()
                return
            TaskDetailDialog(self, row).exec()
        except Exception as exc:
            report_error(self, "任务详情加载失败", exc)

    def open_dialog(self):
        """0.1.5 版「待核验任务」对话框入口（ReviewDialog），与页内操作等效，
        均走 ReviewService 存活守卫；保留以兼容既有使用习惯与回归测试。"""
        self.win.open_review()
        self.refresh()

    def view_logs(self):
        tid = self.selected_id()
        if not tid:
            QMessageBox.information(self, "请先选择", "请先选中一条待核验任务。")
            return
        from ..main_window import ExecutionLogDialog
        ExecutionLogDialog(self, self.win.repo, tid).exec()