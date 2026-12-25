"""统一顶部状态栏组件（TP-UI-STD-002 §2，0.2.0 视觉重构）。

展示：品牌与副标题｜节点状态｜hnwb/sxjob 双平台独立状态｜
运行模式胶囊（模拟=青绿）｜企微登录状态（未接入）｜授权状态（未接入）｜
北京时间时钟｜最小化到托盘按钮。
所有状态从 MainWindow 持有的真实服务读取。
"""
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel,
                                QPushButton, QScrollArea, QFrame)
from PySide6.QtCore import Signal, Qt, QTimer
from ...config import APP_VERSION
from ...time_utils import business_now


class TopBar(QWidget):
    minimize_requested = Signal()
    notification_requested = Signal()  # TP-NOTIFY-001：点击铃铛打开通知中心

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setFixedHeight(56)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # 状态条内容较宽：放入横向滚动容器
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(56)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setObjectName("TopBarScroll")
        outer.addWidget(scroll)
        content = QWidget()
        content.setObjectName("TopBarContent")
        scroll.setWidget(content)
        layout = QHBoxLayout(content)
        layout.setContentsMargins(18, 8, 18, 8)
        layout.setSpacing(10)
        # 节点状态
        self.node_chip = QLabel("节点：未配置")
        self.node_chip.setObjectName("TopBarChipWarn")
        layout.addWidget(self.node_chip)
        # TP-UI-003 §3.1/§11：两平台独立状态（互不影响）
        self.hnwb_chip = QLabel("hnwb.net：未配置")
        self.hnwb_chip.setObjectName("TopBarChip")
        layout.addWidget(self.hnwb_chip)
        self.sxjob_chip = QLabel("sxjob.net：未配置")
        self.sxjob_chip.setObjectName("TopBarChip")
        layout.addWidget(self.sxjob_chip)
        # 运行模式胶囊（醒目青绿色）
        self.mode_chip = QLabel("模拟运行 ▾")
        self.mode_chip.setObjectName("TopBarChipMode")
        self.mode_chip.setToolTip("当前为模拟发送：所有发送结果均为模拟，不会真实发送企业微信消息。"
                                  "可在「系统设置 → 统一配置」开启真实发送。")
        layout.addWidget(self.mode_chip)
        # 以下芯片保留属性名（兼容测试），视觉上隐藏不占位
        self.wecom_chip = QLabel("企微：未接入")
        self.wecom_chip.setToolTip("企业微信登录状态真实检测尚未实现，待后续版本接入；当前不展示真实登录态。")
        self.wecom_chip.setObjectName("TopBarChipWarn")
        self.wecom_chip.setVisible(False)
        layout.addWidget(self.wecom_chip)
        self.license_chip = QLabel("授权：未接入")
        self.license_chip.setToolTip("正式授权服务尚未接入，本版本不校验授权；不展示虚假授权状态。")
        self.license_chip.setObjectName("TopBarChipWarn")
        self.license_chip.setVisible(False)
        layout.addWidget(self.license_chip)
        self.sync_chip = QLabel("同步：尚未同步")
        self.sync_chip.setObjectName("TopBarChip")
        self.sync_chip.setVisible(False)
        layout.addWidget(self.sync_chip)
        self.system_chip = QLabel("运行中（模拟发送）")
        self.system_chip.setObjectName("TopBarChip")
        self.system_chip.setVisible(False)
        layout.addWidget(self.system_chip)
        self.version_chip = QLabel(f"v{APP_VERSION}")
        self.version_chip.setObjectName("TopBarChip")
        self.version_chip.setVisible(False)
        layout.addWidget(self.version_chip)
        # 弹性空间
        layout.addStretch(1)
        # TP-NOTIFY-001：通知铃铛（未读徽标由 set_unread 更新）
        bell_wrap = QWidget()
        bell_wrap.setObjectName("TopBarBellWrap")
        bw = QHBoxLayout(bell_wrap)
        bw.setContentsMargins(0, 0, 0, 0)
        bw.setSpacing(0)
        self.notify_button = QPushButton("🔔")
        self.notify_button.setObjectName("TopBarBell")
        self.notify_button.setProperty("btnKind", "secondary")
        self.notify_button.setToolTip("通知中心（同步/发送/授权等应用内通知）")
        self.notify_button.setCursor(Qt.PointingHandCursor)
        self.notify_button.clicked.connect(self.notification_requested.emit)
        self.bell_badge = QLabel("")
        self.bell_badge.setObjectName("TopBarBellBadge")
        bw.addWidget(self.notify_button)
        bw.addWidget(self.bell_badge)
        layout.addWidget(bell_wrap)
        # 北京时间时钟
        self.time_label = QLabel()
        self.time_label.setObjectName("TopBarTime")
        layout.addWidget(self.time_label)
        # 最小化到托盘
        self.tray_button = QPushButton("最小化到托盘")
        self.tray_button.setProperty("btnKind", "secondary")
        self.tray_button.clicked.connect(self.minimize_requested.emit)
        layout.addWidget(self.tray_button)
        # 时钟定时器（每秒刷新，GUI 定时器，不涉及后台业务线程）
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._tick_time)
        self._tick_time()
        self._clock.start()

    def set_unread(self, n: int) -> None:
        """TP-NOTIFY-001：未读通知数徽标（0 隐藏；>99 显示 99+）。"""
        try:
            n = int(n)
        except (TypeError, ValueError):
            n = 0
        if n <= 0:
            self.bell_badge.setText("")
            self.bell_badge.setVisible(False)
        else:
            self.bell_badge.setText("99+" if n > 99 else str(n))
            self.bell_badge.setVisible(True)

    def _tick_time(self):
        # TP-INT-001 P1：时钟统一展示北京时间（业务时区），不随系统时区漂移
        now = business_now()
        weekdays = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
        wd = weekdays[now.weekday()]
        self.time_label.setText(now.strftime("%Y-%m-%d %H:%M:%S") + f" {wd}（北京时间）")

    def refresh_platforms(self, states: dict) -> None:
        """TP-UI-003：双平台独立状态（WorkbenchService.get_platform_states 真实口径）。

        单平台异常不影响另一平台展示；绝不显示虚假「已连接」。"""
        for name, chip in (("hnwb", self.hnwb_chip), ("sxjob", self.sxjob_chip)):
            st = states.get(name)
            if st is None:
                chip.setText(f"{name}.net：未配置")
                chip.setObjectName("TopBarChip")
                continue
            label = st.get("state_label") or "未配置"
            chip.setText(f"{name}.net：{label}")
            state = st.get("state")
            if st.get("last_sync_error"):
                chip.setObjectName("TopBarChipErr")
            elif state == "connected_verified":
                chip.setObjectName("TopBarChipOk")
            elif state in ("real_configured",):
                chip.setObjectName("TopBarChip")
            else:
                chip.setObjectName("TopBarChipWarn" if state == "mock_only" else "TopBarChip")
            chip.setToolTip(f"{st.get('label', name)}\n连接状态：{label}\n"
                            f"数据模式：{st.get('mode_label', '')}\n"
                            f"最近同步：{st.get('last_sync_at') or '尚未同步'}\n"
                            f"最近错误：{st.get('last_sync_error') or '无'}")
            chip.style().unpolish(chip)
            chip.style().polish(chip)

    def set_send_mode(self, real: bool) -> None:
        """按真实发送开关刷新模式胶囊（如实反映当前发送模式）。"""
        if real:
            self.mode_chip.setText("真实发送 ▾")
            self.mode_chip.setObjectName("TopBarChipErr")
            self.mode_chip.setToolTip(
                "真实发送已开启：任务执行将通过模拟人工键鼠把消息真实发送到企业微信群"
                "（按群映射后的实际群名）。发送瞬间请勿操作鼠标键盘。"
                "可在「系统设置 → 统一配置」关闭。")
        else:
            self.mode_chip.setText("模拟运行 ▾")
            self.mode_chip.setObjectName("TopBarChipMode")
            self.mode_chip.setToolTip(
                "当前为模拟发送：所有发送结果均为模拟，不会真实发送企业微信消息。"
                "可在「系统设置 → 统一配置」开启真实发送。")
        self.mode_chip.style().unpolish(self.mode_chip)
        self.mode_chip.style().polish(self.mode_chip)

    def refresh(self, node_state: str, node_wxid: str, sync_enabled: bool,
                last_sync_at: str, interval: int) -> None:
        """由 MainWindow 调用，传入真实服务状态。"""
        if node_state == "configured" and node_wxid:
            self.node_chip.setText(f"节点：{node_wxid}")
            self.node_chip.setObjectName("TopBarChip")
        elif node_state == "pending_confirm":
            self.node_chip.setText("节点：待确认（执行暂停）")
            self.node_chip.setObjectName("TopBarChipWarn")
        else:
            self.node_chip.setText("节点：未配置")
            self.node_chip.setObjectName("TopBarChipWarn")
        sync_text = "开启" if sync_enabled else "暂停"
        last_short = (last_sync_at or "").replace("T", " ")
        if len(last_short) >= 19:
            last_short = last_short[11:19]
        self.sync_chip.setText(f"同步：{sync_text} · {interval}s · 最近 {last_short or '尚未同步'}")
        self.sync_chip.setToolTip(f"外部平台自动同步：{sync_text}（模拟数据源，未连接外部平台）\n"
                                  f"间隔 {interval} 秒；最近同步：{last_sync_at or '尚未同步'}")
        for chip in (self.node_chip,):
            chip.style().unpolish(chip)
            chip.style().polish(chip)
