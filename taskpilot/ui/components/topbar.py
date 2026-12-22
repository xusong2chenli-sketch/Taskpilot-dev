"""统一顶部状态栏组件（TP-UI-001 §4）。

展示：软件名/版本号/系统运行状态/节点状态/外部平台同步状态/
企微登录状态（真实检测未实现，固定标注「未接入」，不得伪装真实登录态）。
所有状态从 MainWindow 持有的真实服务读取。
"""
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton, QScrollArea
from PySide6.QtCore import Signal, Qt
from ...config import APP_VERSION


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
        self.wecom_chip = QLabel("企微登录：未接入")
        self.wecom_chip.setToolTip("企业微信登录状态真实检测尚未实现，待后续版本接入；当前不展示真实登录态。")
        self.wecom_chip.setObjectName("TopBarChipWarn")
        layout.addWidget(self.wecom_chip)
        layout.addStretch(1)
        self.tray_button = QPushButton("最小化到托盘")
        self.tray_button.setProperty("btnKind", "secondary")
        self.tray_button.clicked.connect(self.minimize_requested.emit)
        layout.addWidget(self.tray_button)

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