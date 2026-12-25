"""工作台（TP-UI-STD-002 视觉重构）。

六区布局：顶部统计卡（今日任务/执行成功/执行失败/待执行，带彩色图标块）｜
中央左侧任务列表（搜索/状态筛选/平台筛选/刷新/选择联动）｜右侧执行进度卡
＋内容账簿｜左下运行日志卡（级别筛选/刷新/自动滚动/导出/清空需确认且遵循留存
策略）｜右下系统运行状态卡（2×3 六宫格真实状态）｜底部固定控制栏（真实服务，
未实现禁用说明）。

数据全部来自 WorkbenchService/既有 Service 真实查询；空数据显示 0/空状态；
模拟发送明确标注；needs_review 突出「需人工核验」，不提供快捷重发。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
                               QTableWidget, QHeaderView, QTableWidgetItem, QLineEdit,
                               QComboBox, QPushButton, QCheckBox, QProgressBar,
                               QSplitter, QStackedWidget, QFileDialog, QMessageBox,
                               QDialog, QTextEdit, QSizePolicy, QGridLayout, QScrollArea)
from PySide6.QtCore import Signal, Qt

from ...models import task_display_name
from ...time_utils import business_now
from ...repository import platform_of_external_id
from ..components.status_card import StatusCard
from ..components.status_badge import status_label, STATUS_LABELS
from ..components.feedback import hint, empty_label, sync_table_empty, report_error
from ..components.page_header import PageHeader
from ..styles import theme

PLATFORM_FILTER_LABELS = [("全部来源", ""), ("hnwb.net", "hnwb"), ("sxjob.net", "sxjob"),
                          ("本地手工", "manual")]
EXEC_STATUS_LABELS = {"authorized": "已授权待发送", "sending": "发送中",
                      "simulated": "已模拟发送", "completed": "已完成", "success": "成功",
                      "failed": "失败", "needs_review": "需人工核验", "aborted": "已中止"}
EVENT_LEVEL_LABELS = {"info": "信息", "warning": "警告", "error": "错误"}
# 执行记录状态 → 徽标色类（needs_review 用警告橙突出，绝不按普通失败处理）
EXEC_KIND = {"authorized": "primary", "sending": "primary",
             "simulated": "success", "completed": "success", "success": "success",
             "failed": "danger", "needs_review": "warning", "aborted": "neutral"}

SAFETY_ADVICE = {
    "needs_review": "发送结果不确定，需人工核验：请到「人工核验」页确认实际发送情况后再处理。"
                    "系统不提供快捷重发，避免重复发送。",
    "failed": "本次执行失败。请先查看失败原因；是否重试由调度器按既有退避策略决定，"
              "工作台不提供手动重发入口。",
    "sending": "任务正在执行中，请等待执行完成；执行中不可暂停/编辑/删除。",
    "authorized": "已授权待发送，等待调度执行；在途记录不可打断。",
    "aborted": "执行已中止（安全保护），不会自动重发。",
}


def _fmt_time(text) -> str:
    """统一时间展示：ISO/UTC 空格格式 → 'MM-DD HH:MM:SS'（完整值放悬浮提示）。"""
    if not text:
        return "-"
    s = str(text).replace("T", " ")
    return s[5:19] if len(s) >= 19 else s


def _elide(text, limit=60) -> str:
    text = str(text or "")
    return text if len(text) <= limit else text[:limit] + "…"


class ExecutionDetailDialog(QDialog):
    """单条内容执行详情（TP-UI-003 §3.5）：完整内容＋执行记录＋失败原因＋安全建议。"""

    def __init__(self, parent, entry: dict, task: dict):
        super().__init__(parent)
        self.setWindowTitle(f"内容执行详情 · 第 {entry['seq']} 条")
        self.resize(560, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        info = QLabel(
            f"任务：{task_display_name(task.get('external_task_id'), task.get('title')) or task.get('group_name') or task['id']}\n"
            f"执行记录 ID：{entry['execution_id']}    尝试次数：第 {entry['attempt']} 次\n"
            f"状态：{EXEC_STATUS_LABELS.get(entry['status'], entry['status'])}"
            + ("（模拟结果，非真实企微发送）" if entry.get("simulated") else "") + "\n"
            f"开始时间：{entry.get('started_at') or '-'}    结束时间：{entry.get('finished_at') or '-'}")
        info.setWordWrap(True)
        layout.addWidget(info)
        if entry["status"] == "needs_review":
            layout.addWidget(hint("需人工核验：发送结果不确定，不能当作普通失败直接重发。", "warn"))
        detail = entry.get("detail") or ""
        if detail:
            d = QLabel(("失败原因：" if entry["status"] == "failed" else "执行详情：") + detail)
            d.setWordWrap(True)
            layout.addWidget(d)
        advice = SAFETY_ADVICE.get(entry["status"])
        if advice:
            layout.addWidget(hint(advice, "warn" if entry["status"] in ("needs_review", "failed") else "info"))
        layout.addWidget(QLabel("完整消息内容："))
        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(entry.get("full_message") or "（无内容）")
        layout.addWidget(text, 1)
        close = QPushButton("关闭")
        close.setProperty("btnKind", "secondary")
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignRight)


class DashboardPage(QWidget):
    task_detail_requested = Signal(int)

    def __init__(self, win):
        super().__init__()
        self.win = win
        self._selected_task_id = None
        self._ledger_entries = []
        self._events_cache = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 8)
        layout.setSpacing(theme.SPACING)
        # 响应式：本页允许收缩到窄窗，分栏内部滚动/抽屉切换保证内容可读。
        layout.setSizeConstraint(QVBoxLayout.SetNoConstraint)

        # ---- 顶部统计区：四张横向卡片（紧凑版，减少垂直占用） ----
        cards = QHBoxLayout()
        cards.setSpacing(theme.SPACING)
        self.card_today = StatusCard("今日任务", "口径：计划时间为今日的任务数",
                                     icon_text="📋", icon_kind="primary")
        self.card_success = StatusCard("执行成功", "口径：今日任务中已成功（含模拟发送）",
                                       icon_text="✓", icon_kind="success")
        self.card_failed = StatusCard("执行失败", "口径：今日任务中执行失败",
                                      icon_text="✕", icon_kind="danger")
        self.card_waiting = StatusCard("待执行", "口径：今日任务中待发送/等待重试",
                                       icon_text="⏳", icon_kind="warning")
        self._stat_cards = [self.card_today, self.card_success, self.card_failed, self.card_waiting]
        for card in self._stat_cards:
            cards.addWidget(card)
        cards_w = QWidget()
        cards_w.setLayout(cards)
        cards_w.setMaximumHeight(90)
        layout.addWidget(cards_w)
        self.extra_stats = QLabel()
        self.extra_stats.setObjectName("PageSubtitle")
        layout.addWidget(self.extra_stats)

        # ---- 主内容区：左列（任务列表＋运行日志）/ 右列（进度＋账簿＋系统状态） ----
        self.main_split = QSplitter(Qt.Horizontal)
        self.main_split.setChildrenCollapsible(False)
        self.main_split.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(theme.SPACING)
        left_layout.addWidget(self._build_task_card(), 3)
        left_layout.addWidget(self._build_log_card(), 2)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(theme.SPACING)
        right_layout.addWidget(self._build_progress_card())
        right_layout.addWidget(self._build_ledger_card(), 1)
        # 用户要求（2026-12-25）：工作台页面拥挤，系统运行状态卡隐藏不展示
        _sys_card = self._build_system_card()
        _sys_card.setVisible(False)
        right_layout.addWidget(_sys_card, 1)
        self.main_split.addWidget(left)
        self.main_split.addWidget(right)
        self.main_split.setStretchFactor(0, 3)
        self.main_split.setStretchFactor(1, 2)
        self.main_split.setSizes([660, 440])

        # 窄窗模式：右列切换为标签页抽屉
        self.narrow_tabs = QStackedWidget()
        self.narrow_tabs.setVisible(False)
        self.narrow_tabs.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self._narrow_buttons = {}
        narrow_bar = QHBoxLayout()
        narrow_bar.setSpacing(6)
        for key, text in (("tasks", "任务列表"), ("detail", "执行详情"), ("logs", "运行日志")):
            btn = QPushButton(text)
            btn.setProperty("btnKind", "secondary")
            btn.setCheckable(True)
            btn.clicked.connect(lambda checked=False, k=key: self._switch_narrow(k))
            self._narrow_buttons[key] = btn
            narrow_bar.addWidget(btn)
        narrow_bar.addStretch(1)
        self._narrow_bar_widget = QWidget()
        self._narrow_bar_widget.setLayout(narrow_bar)
        self._narrow_bar_widget.setVisible(False)
        self._narrow_mode = False
        layout.addWidget(self._narrow_bar_widget)
        layout.addWidget(self.main_split, 1)
        layout.addWidget(self.narrow_tabs, 1)

        # ---- 底部固定控制栏（节点状态左/主操作居中/辅助右） ----
        layout.addWidget(self._build_control_bar())
        self._narrow_threshold = 1100

    # ---------------- 区域构建 ----------------

    def _card_frame(self, title_text):
        """TP-UI-STD-002：蓝底白字标题栏 + CARD_BG 内容区。"""
        frame = QFrame()
        frame.setObjectName("Card")
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # 蓝色标题栏
        header = QFrame()
        header.setObjectName("CardBlueHeader")
        header.setFixedHeight(36)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(14, 0, 14, 0)
        title = QLabel(title_text)
        title.setObjectName("CardHeaderWhite")
        hl.addWidget(title)
        outer.addWidget(header)
        # 内容区
        body = QWidget()
        body.setObjectName("CardBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        outer.addWidget(body, 1)
        return frame, lay

    def _build_task_card(self):
        frame, lay = self._card_frame("任务列表（选择任务后右侧联动详情）")
        self._task_card = frame
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索标题 / 外部编号 / 群名称")
        self.search_edit.returnPressed.connect(self.refresh_tasks)
        self.search_edit.textChanged.connect(self.refresh_tasks)
        self.status_combo = QComboBox()
        self.status_combo.addItem("全部状态", "")
        for value, label in STATUS_LABELS.items():
            self.status_combo.addItem(label, value)
        self.status_combo.currentIndexChanged.connect(self.refresh_tasks)
        self.platform_combo = QComboBox()
        for label, value in PLATFORM_FILTER_LABELS:
            self.platform_combo.addItem(label, value)
        self.platform_combo.currentIndexChanged.connect(self.refresh_tasks)
        refresh_btn = QPushButton("刷新")
        refresh_btn.setProperty("btnKind", "secondary")
        refresh_btn.clicked.connect(self.refresh)
        bar.addWidget(self.search_edit, 1)
        bar.addWidget(self.status_combo)
        bar.addWidget(self.platform_combo)
        bar.addWidget(refresh_btn)
        lay.addLayout(bar)
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(["编号", "任务标题", "来源平台", "外部任务ID", "状态",
                                              "下次执行", "执行进度", "更新时间", "任务ID"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        self.table.setColumnHidden(8, True)
        self.table.itemSelectionChanged.connect(self._on_task_selected)
        self.table.doubleClicked.connect(self._on_double_click)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        for col, width in enumerate((52, 180, 90, 130, 96, 130, 80, 130)):
            self.table.setColumnWidth(col, width)
        lay.addWidget(self.table, 1)
        self.empty = empty_label("暂无任务：可在「任务管理」新增，或在「平台数据同步」执行同步")
        lay.addWidget(self.empty)
        return frame

    def _build_progress_card(self):
        frame, lay = self._card_frame("执行进度（选中任务）")
        self._progress_card = frame
        self.detail_title = QLabel("未选择任务")
        self.detail_title.setWordWrap(True)
        lay.addWidget(self.detail_title)
        # 大号分数 + 百分比（参考图：居中 284 / 288  +  98.6%）
        score_row = QHBoxLayout()
        score_row.setAlignment(Qt.AlignCenter)
        score_row.setSpacing(12)
        self.progress_fraction = QLabel("0 / 0")
        self.progress_fraction.setObjectName("BigFraction")
        self.progress_fraction.setAlignment(Qt.AlignCenter)
        self.progress_fraction.setMinimumWidth(80)
        self.progress_fraction.setWordWrap(True)
        score_row.addWidget(self.progress_fraction)
        self.progress_percent = QLabel("0%")
        self.progress_percent.setObjectName("BigPercent")
        self.progress_percent.setAlignment(Qt.AlignCenter)
        self.progress_percent.setMinimumWidth(60)
        self.progress_percent.setWordWrap(True)
        score_row.addWidget(self.progress_percent)
        lay.addLayout(score_row)
        # 粗进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("ProgressBigBar")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("")
        self.progress_bar.setTextVisible(False)
        lay.addWidget(self.progress_bar)
        self.progress_label = QLabel("")
        self.progress_label.setObjectName("CardNote")
        self.progress_label.setWordWrap(True)
        self.progress_label.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.progress_label)
        # 图例圆点行（允许换行，防止最大化或窄窗口时裁切）
        legend = QHBoxLayout()
        legend.setSpacing(8)
        legend.setAlignment(Qt.AlignCenter)
        self.count_labels = {}
        _legend_items = [
            ("success", "成功", theme.SUCCESS),
            ("failed", "失败", theme.DANGER),
            ("waiting", "待执行", theme.NEUTRAL),
            ("inflight", "执行中", theme.PRIMARY),
            ("review", "需核验", theme.WARNING),
        ]
        for key, text, color in _legend_items:
            item_w = QWidget()
            item_lay = QHBoxLayout(item_w)
            item_lay.setContentsMargins(0, 0, 0, 0)
            item_lay.setSpacing(4)
            dot = QWidget()
            dot.setObjectName("LegendDot")
            dot.setFixedSize(10, 10)
            dot.setStyleSheet(f"background: {color}; border-radius: 5px;")
            lab = QLabel(f"{text} 0")
            lab.setObjectName("CardNote")
            lab.setMinimumWidth(40)
            self.count_labels[key] = lab
            item_lay.addWidget(dot)
            item_lay.addWidget(lab)
            legend.addWidget(item_w)
        legend.addStretch(1)
        lay.addLayout(legend)
        self.review_hint = hint("该任务存在需人工核验的执行记录：发送结果不确定，请到「人工核验」页处理；"
                                "不提供快捷重发，避免重复发送。", "warn")
        self.review_hint.setVisible(False)
        lay.addWidget(self.review_hint)
        return frame

    def _build_ledger_card(self):
        frame, lay = self._card_frame("发送内容账簿（双击查看完整内容与执行详情）")
        self._ledger_card = frame
        self.ledger_table = QTableWidget(0, 5)
        self.ledger_table.setHorizontalHeaderLabels(["序号", "内容标题/摘要", "状态", "发送时间", "备注"])
        self.ledger_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.ledger_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.ledger_table.verticalHeader().setVisible(False)
        self.ledger_table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        self.ledger_table.doubleClicked.connect(self._on_ledger_double_click)
        self.ledger_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        for col, width in enumerate((44, 220, 100, 130, 160)):
            self.ledger_table.setColumnWidth(col, width)
        lay.addWidget(self.ledger_table, 1)
        self.ledger_empty = empty_label("选择左侧任务后显示内容账簿；尚无执行记录时为空")
        lay.addWidget(self.ledger_empty)
        return frame

    def _build_log_card(self):
        frame, lay = self._card_frame("运行日志（同步 / 状态变化 / 发送 / 人工核验）")
        self._log_card = frame
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.log_level_combo = QComboBox()
        self.log_level_combo.addItem("全部级别", "")
        for value, label in EVENT_LEVEL_LABELS.items():
            self.log_level_combo.addItem(label, value)
        self.log_level_combo.currentIndexChanged.connect(self.refresh_logs)
        log_refresh = QPushButton("刷新")
        log_refresh.setProperty("btnKind", "secondary")
        log_refresh.clicked.connect(self.refresh_logs)
        self.auto_scroll_check = QCheckBox("自动滚动")
        self.auto_scroll_check.setChecked(True)
        self.export_log_btn = QPushButton("导出日志")
        self.export_log_btn.setProperty("btnKind", "secondary")
        self.export_log_btn.clicked.connect(self.export_logs)
        self.clear_log_btn = QPushButton("清空日志")
        self.clear_log_btn.setProperty("btnKind", "danger")
        self.clear_log_btn.setEnabled(False)
        self.clear_log_btn.setToolTip("运行日志为追加式留存记录（发送/核验/状态变化审计依据），"
                                      "当前版本不提供清空；如需归档请使用「导出日志」。")
        bar.addWidget(self.log_level_combo)
        bar.addWidget(log_refresh)
        bar.addWidget(self.auto_scroll_check)
        bar.addStretch(1)
        bar.addWidget(self.export_log_btn)
        bar.addWidget(self.clear_log_btn)
        lay.addLayout(bar)
        self.log_table = QTableWidget(0, 4)
        self.log_table.setHorizontalHeaderLabels(["时间", "级别", "来源", "事件内容"])
        self.log_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.log_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.log_table.verticalHeader().setVisible(False)
        self.log_table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        self.log_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.log_table.horizontalHeader().setStretchLastSection(True)
        for col, width in enumerate((130, 60, 80)):
            self.log_table.setColumnWidth(col, width)
        lay.addWidget(self.log_table, 1)
        self.log_empty = empty_label("暂无运行事件：执行同步或任务操作后在此显示")
        lay.addWidget(self.log_empty)
        return frame

    def _build_system_card(self):
        """TP-UI-STD-002：2×3 六宫格系统运行状态（参考图：带图标小卡片网格）。"""
        frame, lay = self._card_frame("系统运行状态（真实服务状态）")
        self._system_card = frame
        self.system_labels = {}
        grid = QGridLayout()
        grid.setSpacing(10)
        _sys_items = [
            ("node", "◉", "节点服务"),
            ("database", "⛁", "数据库"),
            ("sync", "⇅", "数据同步"),
            ("scheduler", "◷", "任务调度"),
            ("sender", "✈", "发送引擎"),
            ("license", "✦", "软件授权"),
        ]
        for idx, (key, icon, label) in enumerate(_sys_items):
            row_i, col_i = divmod(idx, 3)
            cell = QFrame()
            cell.setObjectName("SystemItem")
            cell.setStyleSheet(f"background: #F0F4FA; border-radius: 8px; padding: 10px;")
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(10, 8, 10, 8)
            cl.setSpacing(4)
            icon_row = QHBoxLayout()
            icon_row.setSpacing(6)
            icon_lab = QLabel(icon)
            icon_lab.setStyleSheet(f"color: {theme.PRIMARY}; font-size: 16px; background: transparent;")
            name = QLabel(label)
            name.setStyleSheet(f"color: {theme.TEXT}; font-size: 12px; font-weight: 500; background: transparent;")
            icon_row.addWidget(icon_lab)
            icon_row.addWidget(name, 1)
            cl.addLayout(icon_row)
            state = QLabel("检测中...")
            state.setWordWrap(True)
            state.setStyleSheet(f"color: {theme.SUCCESS}; font-size: 12px; font-weight: 500; background: transparent;")
            cl.addWidget(state)
            grid.addWidget(cell, row_i, col_i)
            self.system_labels[key] = (name, state)
        self._system_grid = grid
        lay.addLayout(grid)
        return frame

    def _build_control_bar(self):
        frame = QFrame()
        frame.setObjectName("Card")
        bar = QHBoxLayout(frame)
        bar.setContentsMargins(18, 10, 18, 10)
        bar.setSpacing(10)
        # 左侧节点状态（绿色圆点前缀）
        self.control_node_label = QLabel("● 节点：未配置")
        self.control_node_label.setObjectName("CardNote")
        self.control_node_label.setStyleSheet(f"color: {theme.SUCCESS}; font-size: 13px; font-weight: 500;")
        self.control_node_label.setWordWrap(True)
        bar.addWidget(self.control_node_label, 1)
        # 居中按钮组（参考图：暂停蓝/停止红/同步绿/收起灰）
        center = QHBoxLayout()
        center.setSpacing(10)
        self.pause_btn = QPushButton("暂停任务")
        self.pause_btn.clicked.connect(lambda: self._task_control("pause"))
        self.stop_btn = QPushButton("停止任务")
        self.stop_btn.setProperty("btnKind", "danger")
        self.stop_btn.clicked.connect(lambda: self._task_control("stop"))
        self.sync_btn = QPushButton("立即同步")
        self.sync_btn.setProperty("btnKind", "success")
        self.sync_btn.clicked.connect(self._on_manual_sync)
        self.resume_btn = QPushButton("继续任务")
        self.resume_btn.setProperty("btnKind", "secondary")
        self.resume_btn.clicked.connect(lambda: self._task_control("resume"))
        self.stop_all_btn = QPushButton("停止全部任务")
        self.stop_all_btn.setProperty("btnKind", "danger")
        self.stop_all_btn.clicked.connect(self._on_stop_all)
        for btn in (self.pause_btn, self.stop_btn, self.sync_btn, self.resume_btn, self.stop_all_btn):
            btn.setMinimumHeight(38)
            btn.setCursor(Qt.PointingHandCursor)
            center.addWidget(btn)
        bar.addLayout(center, 2)
        self.collapse_btn = QPushButton("收起详情面板")
        self.collapse_btn.setProperty("btnKind", "secondary")
        self.collapse_btn.setMinimumHeight(38)
        self.collapse_btn.setCursor(Qt.PointingHandCursor)
        self.collapse_btn.clicked.connect(self._toggle_detail_panel)
        bar.addWidget(self.collapse_btn, 0, Qt.AlignRight)
        return frame

    # ---------------- 刷新（全部走 Service，异常统一反馈不崩溃） ----------------

    def refresh(self):
        try:
            self._refresh_impl()
        except Exception as exc:
            report_error(self, "工作台数据加载失败", exc)

    def _refresh_impl(self):
        wb = self.win.workbench
        stats = wb.get_stats()
        total = stats["today_total"] or 0
        succ = stats["today_success"] or 0
        fail = stats["today_failed"] or 0
        wait = stats["today_waiting"] or 0

        def _pct(n):
            return f"{n / total * 100:.1f}%" if total else "—"

        self.card_today.set_value(total)
        self.card_success.set_value(succ, color=theme.SUCCESS, rate=_pct(succ))
        self.card_failed.set_value(fail, color=theme.DANGER, rate=_pct(fail))
        self.card_waiting.set_value(wait, color=theme.WARNING, rate=_pct(wait))
        self.extra_stats.setText(
            f"全库任务 {stats['all_total']} · 执行中 {stats['running_total']} · "
            f"待人工核验 {stats['review_total']}（统计时间：今日 {business_now().strftime('%Y-%m-%d')}，北京时间）")
        self.refresh_tasks()
        self.refresh_logs()
        self._refresh_system()
        self._refresh_control_bar()

    def refresh_tasks(self):
        try:
            wb = self.win.workbench
            rows = wb.list_tasks(keyword=self.search_edit.text(),
                                 status=self.status_combo.currentData(),
                                 platform=self.platform_combo.currentData())
            self._fill_task_table(rows)
            # 选中联动：保留仍存在的选中项；否则选第一行；无数据清空详情
            ids = [r["id"] for r in rows]
            if self._selected_task_id in ids:
                self._select_row_by_id(self._selected_task_id)
            elif ids:
                self.table.selectRow(0)
            else:
                self._selected_task_id = None
                self._show_detail(None)
        except Exception as exc:
            report_error(self, "任务列表加载失败", exc)

    def _fill_task_table(self, rows):
        self.table.setRowCount(len(rows))
        wb = self.win.workbench
        platform_names = {"hnwb": "hnwb.net", "sxjob": "sxjob.net", "manual": "本地手工"}
        for i, row in enumerate(rows):
            title = row.get("title") or task_display_name(row.get("external_task_id"), row.get("title")) \
                    or row.get("group_name") or "-"
            detail = wb.get_task_detail(row["id"])
            prog = detail["progress"] if detail else {"done": 0, "total": 0}
            prog_text = f"{prog['done']}/{prog['total']}" if prog["total"] else "未执行"
            values = [row["id"], _elide(title, 40), platform_names.get(row.get("platform"), row.get("platform") or "-"),
                      row.get("external_task_id") or "-", status_label(row["status"]),
                      _fmt_time(row.get("scheduled_at")), prog_text,
                      _fmt_time(row.get("updated_at")), row["id"]]
            for j, v in enumerate(values):
                item = QTableWidgetItem(str(v if v is not None else ""))
                item.setToolTip(str(v if v is not None else ""))
                self.table.setItem(i, j, item)
        sync_table_empty(self.table, self.empty, len(rows))

    def _select_row_by_id(self, task_id):
        for i in range(self.table.rowCount()):
            item = self.table.item(i, 8)
            if item and int(item.text()) == task_id:
                if self.table.currentRow() != i:
                    self.table.selectRow(i)
                return

    def _on_task_selected(self):
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 8)
        if item is None:
            return
        tid = int(item.text())
        if tid == self._selected_task_id:
            return
        self._selected_task_id = tid
        try:
            self._show_detail(self.win.workbench.get_task_detail(tid))
        except Exception as exc:
            report_error(self, "任务详情加载失败", exc)
        # 选中任务后即时按新任务状态重算控制栏按钮
        self._refresh_control_bar()

    def _show_detail(self, detail):
        if detail is None:
            self.detail_title.setText("未选择任务")
            self.progress_fraction.setText("0 / 0")
            self.progress_percent.setText("0%")
            self.progress_bar.setValue(0)
            self.progress_label.setText("")
            for lab in self.count_labels.values():
                lab.setText(lab.text().split(" ")[0] + " 0")
            self.review_hint.setVisible(False)
            self._ledger_entries = []
            self.ledger_table.setRowCount(0)
            sync_table_empty(self.ledger_table, self.ledger_empty, 0)
            return
        task, summary, ledger, prog = detail["task"], detail["summary"], detail["ledger"], detail["progress"]
        name = task_display_name(task.get("external_task_id"), task.get("title")) or task.get("group_name") or f"任务 {task['id']}"
        platform = {"hnwb": "hnwb.net", "sxjob": "sxjob.net", "manual": "本地手工"}.get(
            platform_of_external_id(task.get("external_task_id")), "未知来源")
        self.detail_title.setText(
            f"{name}\n来源：{platform} · 任务ID {task['id']} · 外部ID {task.get('external_task_id') or '-'} · "
            f"节点 {task.get('wxid') or '-'}\n计划时间：{task.get('scheduled_at') or '-'} · 状态：{status_label(task['status'])}")
        # 大号分数 + 百分比
        self.progress_fraction.setText(f"{prog['done']} / {prog['total']}")
        pct = prog["percent"]
        pct_display = f"{pct:.1f}%" if prog["total"] else "0%"
        self.progress_percent.setText(pct_display)
        self.progress_bar.setValue(int(pct))
        self.progress_label.setText(prog.get("note", ""))
        # 图例数值
        s = summary or {"success": 0, "failed": 0, "needs_review": 0, "inflight": 0}
        waiting = 1 if task["status"] in ("pending", "retry_wait") else 0
        _legend_names = {"success": "成功", "failed": "失败", "waiting": "待执行",
                         "inflight": "执行中", "review": "需核验"}
        for key, value in (("success", s["success"]), ("failed", s["failed"]),
                           ("waiting", waiting), ("inflight", s["inflight"]),
                           ("review", s["needs_review"])):
            self.count_labels[key].setText(f"{_legend_names[key]} {value}")
        self.review_hint.setVisible(task["status"] == "needs_review" or s["needs_review"] > 0)
        self._ledger_entries = ledger
        self._fill_ledger(ledger)

    def _fill_ledger(self, ledger):
        self.ledger_table.setRowCount(len(ledger))
        for i, e in enumerate(ledger):
            note = "模拟结果" if e.get("simulated") else ""
            if e["status"] == "needs_review":
                note = "需人工核验，勿直接重发"
            elif e["status"] == "failed":
                note = _elide(e.get("detail") or "失败", 40)
            values = [e["seq"], _elide(e.get("summary"), 60),
                      EXEC_STATUS_LABELS.get(e["status"], e["status"]),
                      _fmt_time(e.get("finished_at") or e.get("started_at")), note]
            for j, v in enumerate(values):
                item = QTableWidgetItem(str(v))
                item.setToolTip(str(v))
                if j == 2:
                    kind = EXEC_KIND.get(e["status"], "neutral")
                    item.setForeground(Qt.GlobalColor.red if kind == "danger" else Qt.GlobalColor.darkYellow
                                       if kind == "warning" else Qt.GlobalColor.darkGreen
                                       if kind == "success" else Qt.GlobalColor.gray)
                self.ledger_table.setItem(i, j, item)
        sync_table_empty(self.ledger_table, self.ledger_empty, len(ledger))

    def _on_ledger_double_click(self, index):
        row = index.row()
        if 0 <= row < len(self._ledger_entries) and self._selected_task_id is not None:
            task = self.win.repo.get(self._selected_task_id)
            if task is None:
                return
            dlg = ExecutionDetailDialog(self, self._ledger_entries[row], task)
            dlg.exec()

    def _on_double_click(self, index):
        item = self.table.item(index.row(), 8)
        if item:
            self.task_detail_requested.emit(int(item.text()))

    # ---------------- 日志面板 ----------------

    def refresh_logs(self):
        try:
            events = self.win.workbench.get_events(limit=300, level=self.log_level_combo.currentData())
            self._events_cache = events
            self.log_table.setRowCount(len(events))
            source_names = {"send": "发送", "status": "状态", "review": "核验"}
            for i, e in enumerate(events):
                values = [_fmt_time(e["time"]), EVENT_LEVEL_LABELS.get(e["level"], e["level"]),
                          source_names.get(e["source"], e["source"]), _elide(e["text"], 120)]
                for j, v in enumerate(values):
                    item = QTableWidgetItem(str(v))
                    item.setToolTip(str(v))
                    if j == 1:
                        item.setForeground(Qt.GlobalColor.red if e["level"] == "error"
                                           else Qt.GlobalColor.darkYellow if e["level"] == "warning"
                                           else Qt.GlobalColor.gray)
                    self.log_table.setItem(i, j, item)
            sync_table_empty(self.log_table, self.log_empty, len(events))
            if self.auto_scroll_check.isChecked() and events:
                self.log_table.scrollToTop()
        except Exception as exc:
            report_error(self, "运行日志加载失败", exc)

    def export_logs(self):
        path, _ = QFileDialog.getSaveFileName(self, "导出运行日志", "taskpilot_运行日志.txt",
                                              "文本文件 (*.txt)")
        if not path:
            return
        try:
            count = self.win.workbench.export_events(path, limit=1000)
            QMessageBox.information(self, "导出完成",
                                    f"已导出 {count} 条运行事件（仅事件文本，不含密钥与原始报文）。")
        except Exception as exc:
            report_error(self, "日志导出失败", exc)

    # ---------------- 系统状态 / 控制栏 ----------------

    def _refresh_system(self):
        try:
            states = self.win.workbench.get_system_states()
        except Exception:
            states = {}
        # D-004：确保六格全部填充，不允许空白块
        _default_labels = {
            "node": "节点服务", "database": "数据库", "sync": "数据同步",
            "scheduler": "任务调度", "sender": "发送引擎", "license": "软件授权",
        }
        for key, (name, state) in self.system_labels.items():
            st = states.get(key) or {}
            label = st.get("label") or _default_labels.get(key, key)
            name.setText(label)
            ok = st.get("ok")
            note = st.get("note", "")
            if ok is None:
                # 服务未接入或未获取状态
                mark = "未接入" if key in ("sender", "license") else "未获取"
                state.setText(f"{mark}{(' · ' + note) if note else ''}")
                state.setStyleSheet(f"color: {theme.WARNING}; font-size: 12px; font-weight: 500; background: transparent;")
            elif ok:
                state.setText(f"正常{(' · ' + note) if note else ''}")
                state.setStyleSheet(f"color: {theme.SUCCESS}; font-size: 12px; font-weight: 500; background: transparent;")
            else:
                # 发送引擎关闭真实发送时属"未开启"而非"未接入"；授权仍为未接入
                if key == "sender":
                    mark = "未开启"
                elif key == "license":
                    mark = "未接入"
                else:
                    mark = "异常"
                state.setText(f"{mark}{(' · ' + note) if note else ''}")
                state.setStyleSheet(f"color: {theme.DANGER}; font-size: 12px; font-weight: 500; background: transparent;")

    def _refresh_control_bar(self):
        node = self.win.node_service.get_node()
        try:
            real_send = bool(self.win.settings.get_real_send())
        except Exception:  # noqa: BLE001 —— 读取异常按模拟（fail closed）
            real_send = False
        mode_text = "真实发送模式" if real_send else "模拟模式"
        if node["state"] == "configured" and node.get("wxid"):
            self.control_node_label.setText(f"● 节点：{node['wxid']}（单机单节点） · {mode_text}")
            self.control_node_label.setStyleSheet(f"color: {theme.SUCCESS}; font-size: 13px; font-weight: 500;")
        else:
            self.control_node_label.setText(f"● 节点：未配置/待确认（配置前不执行任务） · {mode_text}")
            self.control_node_label.setStyleSheet(f"color: {theme.WARNING}; font-size: 13px; font-weight: 500;")
        busy = getattr(self.win, "_manual_sync_pending", False)
        self.sync_btn.setEnabled(not busy)
        self.sync_btn.setToolTip("调用真实同步服务：按两平台配置分别同步；未配置平台自动跳过。"
                                 if not busy else "同步进行中，请等待本轮结束")
        row = self.win.repo.get(self._selected_task_id) if self._selected_task_id else None
        status = row["status"] if row else None
        self.pause_btn.setEnabled(status in ("pending", "retry_wait"))
        self.resume_btn.setEnabled(status in ("paused", "stopped"))
        self.stop_btn.setEnabled(status in ("pending", "retry_wait", "paused"))
        self.pause_btn.setToolTip("仅待发送/等待重试任务可暂停；执行中/待核验/终态不可操作"
                                  if not self.pause_btn.isEnabled() else "暂停选中任务（不再被调度领取）")
        self.resume_btn.setToolTip("仅已暂停/已停止任务可恢复为待发送"
                                   if not self.resume_btn.isEnabled() else "恢复选中任务为待发送")
        self.stop_btn.setToolTip("仅待发送/等待重试/已暂停任务可停止"
                                 if not self.stop_btn.isEnabled() else "停止选中任务（不再执行）")
        self.stop_all_btn.setToolTip("停止全部可停止任务（待发送/等待重试/已暂停）；"
                                     "执行中、待人工核验与终态任务不受影响")

    def _task_control(self, action):
        tid = self._selected_task_id
        if tid is None:
            QMessageBox.information(self, "未选择任务", "请先在任务列表中选择要操作的任务。")
            return
        row = self.win.repo.get(tid)
        if row is None:
            QMessageBox.warning(self, "任务不存在", "任务不存在或已被删除。")
            self.refresh()
            return
        name = task_display_name(row.get("external_task_id"), row.get("title")) or row.get("group_name") or f"任务 {tid}"
        prompts = {
            "pause": ("确认暂停任务", f"确定暂停任务「{_elide(name, 40)}」（ID {tid}）吗？\n"
                      "作用范围：仅该任务；暂停后不再被调度领取，可随时继续。"),
            "resume": ("确认继续任务", f"确定继续任务「{_elide(name, 40)}」（ID {tid}）吗？\n"
                       "作用范围：仅该任务；恢复为待发送，由调度器按计划时间执行（模拟发送）。"),
            "stop": ("确认停止任务", f"确定停止任务「{_elide(name, 40)}」（ID {tid}）吗？\n"
                     "作用范围：仅该任务；停止后不再执行，可手动继续。"),
        }
        title, text = prompts[action]
        if QMessageBox.question(self, title, text) != QMessageBox.Yes:
            return
        try:
            svc = self.win.service
            changed = {"pause": svc.pause_task, "resume": svc.resume_task, "stop": svc.stop_task}[action](tid)
            if changed:
                self.win.statusBar().showMessage(f"任务 {tid} 已{'暂停' if action == 'pause' else '继续' if action == 'resume' else '停止'}")
            else:
                QMessageBox.information(self, "未变更", "任务状态已变化，本次操作未生效（已记录日志）。")
            self.win.refresh()
            self.refresh()
        except ValueError as exc:
            QMessageBox.warning(self, "操作被拒绝", str(exc))
            self.refresh()
        except Exception as exc:
            report_error(self, "任务控制操作失败", exc)

    def _on_stop_all(self):
        text = ("确定停止全部可停止任务吗？\n"
                "作用范围：所有「待发送 / 等待重试 / 已暂停」任务将停止，不再执行。\n"
                "不受影响：执行中（发送中）、待人工核验与已完成/失败等终态任务绝不打断。\n"
                "停止后可在任务列表逐个「继续任务」恢复。")
        if QMessageBox.question(self, "确认停止全部任务", text) != QMessageBox.Yes:
            return
        try:
            result = self.win.service.stop_all_tasks()
            QMessageBox.information(self, "停止全部任务结果",
                                    f"已停止 {len(result['stopped'])} 条任务；"
                                    f"跳过 {len(result['skipped'])} 条（在途发送/待核验/终态或状态已变化）。")
            self.win.refresh()
            self.refresh()
        except Exception as exc:
            report_error(self, "停止全部任务失败", exc)

    def _on_manual_sync(self):
        if getattr(self.win, "_manual_sync_pending", False):
            return
        self.win.manual_sync()
        self._refresh_control_bar()

    # ---------------- 响应式 / 面板收起 ----------------

    def _toggle_detail_panel(self):
        sizes = self.main_split.sizes()
        if len(sizes) == 2 and sizes[1] > 0 and not self._narrow_mode:
            self._saved_sizes = sizes
            self.main_split.setSizes([sum(sizes), 0])
            self.collapse_btn.setText("展开详情面板")
        else:
            self.main_split.setSizes(getattr(self, "_saved_sizes", [620, 420]))
            self.collapse_btn.setText("收起详情面板")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow = event.size().width() < self._narrow_threshold
        if narrow != self._narrow_mode:
            self._set_narrow_mode(narrow)

    def _set_narrow_mode(self, narrow: bool):
        self._narrow_mode = narrow
        self._narrow_bar_widget.setVisible(narrow)
        self.main_split.setVisible(not narrow)
        self.narrow_tabs.setVisible(narrow)
        if narrow:
            # 右列三卡与左列两卡移入标签页抽屉（同一控件，不重复创建）
            detail_page = QWidget()
            dl = QVBoxLayout(detail_page)
            dl.setContentsMargins(0, 0, 0, 0)
            dl.setSpacing(theme.SPACING)
            dl.addWidget(self._progress_card)
            dl.addWidget(self._ledger_card, 1)
            dl.addWidget(self._system_card)
            log_page = QWidget()
            ll = QVBoxLayout(log_page)
            ll.setContentsMargins(0, 0, 0, 0)
            ll.addWidget(self._log_card)
            while self.narrow_tabs.count():
                old = self.narrow_tabs.widget(0)
                self.narrow_tabs.removeWidget(old)
                if old is not self._task_card:
                    for card in (self._progress_card, self._ledger_card, self._system_card,
                                 self._log_card):
                        if card.parentWidget() is old:
                            card.setParent(None)
                    old.deleteLater()
            self.narrow_tabs.addWidget(self._task_card)
            self.narrow_tabs.addWidget(detail_page)
            self.narrow_tabs.addWidget(log_page)
            self._switch_narrow("tasks")
        else:
            while self.narrow_tabs.count():
                old = self.narrow_tabs.widget(0)
                self.narrow_tabs.removeWidget(old)
                if old is not self._task_card:
                    for card in (self._progress_card, self._ledger_card, self._system_card,
                                 self._log_card):
                        if card.parentWidget() is old:
                            card.setParent(None)
                    old.deleteLater()
            left = self.main_split.widget(0)
            right = self.main_split.widget(1)
            left.layout().addWidget(self._task_card, 3)
            left.layout().addWidget(self._log_card, 2)
            right.layout().addWidget(self._progress_card)
            right.layout().addWidget(self._ledger_card, 1)
            right.layout().addWidget(self._system_card)
            self.main_split.setSizes(getattr(self, "_saved_sizes", [620, 420]))
            self.collapse_btn.setText("收起详情面板")

    def _switch_narrow(self, key):
        idx = {"tasks": 0, "detail": 1, "logs": 2}.get(key, 0)
        self.narrow_tabs.setCurrentIndex(idx)
        for k, btn in self._narrow_buttons.items():
            btn.setChecked(k == key)
