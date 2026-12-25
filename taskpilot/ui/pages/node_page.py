"""节点设置页（TP-UI-001 §5.7）：第一版只允许一个节点 wxid。

展示当前节点 wxid/配置状态/修改入口/变更确认提示；配置与修改复用既有
NodeConfigDialog（二次确认、在途发送保护、不匹配任务清扫均由服务层执行）。
严格执行 wxid 完全匹配规则，不允许多节点执行。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
                               QTableWidget, QHeaderView, QTableWidgetItem, QScrollArea, QGridLayout)
from PySide6.QtCore import Qt

from ..components.feedback import hint, empty_label, sync_table_empty, report_error
from ..components.page_header import PageHeader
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


class NodePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = PageHeader("节点设置", "单机单节点 · 一台电脑只允许配置一个节点 wxid")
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
        grid.addWidget(hint("任务 wxid 必须与本机节点 wxid 完全一致（去除首尾空格后精确匹配，区分大小写）才会被接收和执行。"
                              "空 wxid、未配置节点、待确认节点一律禁止执行。修改节点期间禁止启动新的发送，"
                              "在途发送受保护机制约束（不会因等待超时被强制终止）。", "warn"), 0, 0, 1, 2)

        # 左列：节点信息
        info_card, fl = _card_frame("节点信息")
        self.info_label = QLabel()
        self.info_label.setWordWrap(True)
        fl.addWidget(self.info_label)
        bar = QHBoxLayout()
        config_btn = QPushButton("配置 / 修改节点")
        config_btn.clicked.connect(self.open_config)
        bar.addWidget(config_btn)
        refresh = QPushButton("刷新")
        refresh.setProperty("btnKind", "secondary")
        refresh.clicked.connect(self.refresh)
        bar.addWidget(refresh)
        bar.addStretch(1)
        fl.addLayout(bar)
        fl.addWidget(hint("变更确认提示：修改节点 wxid 需在弹出的配置窗口中二次确认；"
                              "修改后与新节点不匹配的未完成任务将停止执行（历史记录保留不删除）。"
                              "本页面不提供第二个节点的任何配置入口。", "info"))
        grid.addWidget(info_card, 1, 0, Qt.AlignTop)

        # 右列：节点变更记录
        # TP-UI-002-07：节点变更记录（NodeService.change_log，最近 50 条，最新在前）
        log_card, log_lay = _card_frame("节点变更记录（最近 50 条，最新在前；来自服务层操作日志）")
        self.log_table = QTableWidget(0, 6)
        self.log_table.setHorizontalHeaderLabels(["时间", "操作", "原wxid", "新wxid", "结果", "说明"])
        self.log_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.log_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.log_table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        log_lay.addWidget(self.log_table, 1)
        self.log_empty = empty_label("暂无节点变更记录")
        log_lay.addWidget(self.log_empty)
        grid.addWidget(log_card, 1, 1, Qt.AlignTop)
        grid.setRowStretch(2, 1)

    def refresh(self):
        try:
            self._refresh_impl()
        except Exception as exc:  # TP-UI-002-08：加载失败不崩溃，统一提示
            report_error(self, "节点信息加载失败", exc)

    def _refresh_impl(self):
        node = self.win.node_service.get_node()
        state_labels = {"configured": "已配置", "pending_confirm": "待确认（存在多个历史账号）",
                        "unconfigured": "未配置"}
        state = node["state"]
        lines = [f"当前节点 wxid：{node.get('wxid') or '（未配置）'}",
                 f"节点配置状态：{state_labels.get(state, state)}",
                 f"配置时间：{node.get('configured_at') or '-'}    节点版本：{node.get('version', '-')}"]
        if state == "configured":
            acc = self.win.node_service.accounts.repo.find_by_wxid(node["wxid"]) or {}
            lines.append(f"节点名称：{acc.get('display_name') or '-'}    备注：{acc.get('note') or '-'}")
        elif state == "pending_confirm":
            lines.append("存在多个历史账号：请在配置窗口中明确选定唯一节点（其余停用保留，不删除）。")
        else:
            lines.append("未配置节点前，程序不会导入或执行任何任务。")
        active = self.win.repo.active_lease_count()
        lines.append(f"当前在途执行：{active} 条（活跃租约；修改节点须等待其安全结束或转人工核验）")
        self.info_label.setText("\n".join(lines))
        self._refresh_change_log()

    def _refresh_change_log(self):
        logs = self.win.node_service.change_log()[-50:]
        logs.reverse()  # 最新在前
        self.log_table.setRowCount(len(logs))
        for i, r in enumerate(logs):
            values = [r.get("time") or "-", r.get("operation") or "-",
                      r.get("from_wxid") or "-", r.get("to_wxid") or "-",
                      r.get("result") or "-", r.get("detail") or ""]
            for j, v in enumerate(values):
                self.log_table.setItem(i, j, QTableWidgetItem(str(v)))
        self.log_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.log_table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        for _c, _w in enumerate((165, 120, 130, 130, 90, 260)):
            self.log_table.setColumnWidth(_c, _w)
        sync_table_empty(self.log_table, self.log_empty, len(logs))

    def open_config(self):
        self.win.open_node_config()
        self.refresh()