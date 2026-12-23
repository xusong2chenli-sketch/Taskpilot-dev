"""统一顶部状态栏组件（TP-UI-001 §4）。

展示：软件名/版本号/系统运行状态/节点状态/外部平台同步状态/
企微登录状态（真实检测未实现，固定标注「未接入」，不得伪装真实登录态）。
所有状态从 MainWindow 持有的真实服务读取。
"""
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton, QScrollArea
from PySide6.QtCore import Signal, Qt, QTimer
from ...config import APP_VERSION
from ...time_utils import business_now


class TopBar(QWidget):
    minimize_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setFixedHeight(52)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # 状态条内容较宽：放入横向滚动容器，窗口缩小时出滚动条而不是撑宽窗口
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(52)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setObjectName("TopBarScroll")
        outer.addWidget(scroll)
        content = QWidget()
        content.setObjectName("TopBarContent")
        scroll.setWidget(content)
        layout = QHBoxLayout(content)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(8)
        title = QLabel("TaskPilot")
        title.setObjectName("TopBarTitle")
        layout.addWidget(title)
        self.version_chip = QLabel(f"开发测试版 v{APP_VERSION}")
        self.version_chip.setObjectName("TopBarChip")
        layout.addWidget(self.version_chip)
        self.system_chip = QLabel("运行中（模拟发送）")
        self.system_chip.setObjectName("TopBarChip")
        layout.addWidget(self.system_chip)
        self.node_chip = QLabel("节点：未配置")
        self.node_chip.setObjectName("TopBarChipWarn")
        layout.addWidget(self.node_chip)
        self.sync_chip = QLabel("同步：尚未同步")
        self.sync_chip.setObjectName("TopBarChip")
        layout.addWidget(self.sync_chip)
        # TP-UI-003 §3.1/§11：两平台独立状态（互不影响），运行模式醒目标识
        self.hnwb_chip = QLabel("hnwb.net：未配置")
        self.hnwb_chip.setObjectName("TopBarChip")
        layout.addWidget(self.hnwb_chip)
        self.sxjob_chip = QLabel("sxjob.net：未配置")
        self.sxjob_chip.setObjectName("TopBarChip")
        layout.addWidget(self.sxjob_chip)
        self.mode_chip = QLabel("模拟模式")
        self.mode_chip.setObjectName("TopBarChipMode")
        self.mode_chip.setToolTip("真实企业微信发送尚未接入：当前所有发送均为模拟结果，不代表真实发送成功。")
        layout.addWidget(self.mode_chip)
        self.wecom_chip = QLabel("企微登录：未接入")
        self.wecom_chip.setToolTip("企业微信登录状态真实检测尚未实现，待后续版本接入；当前不展示真实登录态。")
        self.wecom_chip.setObjectName("TopBarChipWarn")
        layout.addWidget(self.wecom_chip)
        self.license_chip = QLabel("授权：未接入")
        self.license_chip.setToolTip("正式授权服务尚未接入，本版本不校验授权；不展示虚假授权状态。")
        self.license_chip.setObjectName("TopBarChipWarn")
        layout.addWidget(self.license_chip)
        self.time_label = QLabel()
        self.time_label.setObjectName("TopBarTime")
        layout.addWidget(self.time_label)
        layout.addStretch(1)
        self.tray_button = QPushButton("最小化到托盘")
        self.tray_button.setProperty("btnKind", "secondary")
        self.tray_button.clicked.connect(self.minimize_requested.emit)
        layout.addWidget(self.tray_button)
        # 顶栏时间：每秒刷新（GUI 定时器，不涉及后台业务线程）
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._tick_time)
        self._tick_time()
        self._clock.start()

    def _tick_time(self):
        # TP-INT-001 P1：时钟统一展示北京时间（业务时区），不随系统时区漂移
        self.time_label.setText(business_now().strftime("%Y-%m-%d %H:%M:%S") + "（北京时间）")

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
            last_short = last_short[11:19]  # 顶栏只展示时分秒，完整时间见悬停提示与同步页
        self.sync_chip.setText(f"同步：{sync_text} · {interval}s · 最近 {last_short or '尚未同步'}")
        self.sync_chip.setToolTip(f"外部平台自动同步：{sync_text}（模拟数据源，未连接外部平台）\n"
                                  f"间隔 {interval} 秒；最近同步：{last_sync_at or '尚未同步'}")
        # objectName 变更后需重新抛光样式
        for chip in (self.node_chip,):
            chip.style().unpolish(chip)
            chip.style().polish(chip)