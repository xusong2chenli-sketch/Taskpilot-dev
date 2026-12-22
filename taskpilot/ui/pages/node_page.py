"""节点设置页（TP-UI-001 §5.7）：第一版只允许一个节点 wxid。

展示当前节点 wxid/配置状态/修改入口/变更确认提示；配置与修改复用既有
NodeConfigDialog（二次确认、在途发送保护、不匹配任务清扫均由服务层执行）。
严格执行 wxid 完全匹配规则，不允许多节点执行。
"""
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame

from ..components.feedback import hint
from ..styles import theme


class NodePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(theme.SPACING)
        title = QLabel("节点设置")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("单机单节点 · 一台电脑只允许配置一个节点 wxid")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)
        layout.addWidget(hint("任务 wxid 必须与本机节点 wxid 完全一致（去除首尾空格后精确匹配，区分大小写）才会被接收和执行。"
                              "空 wxid、未配置节点、待确认节点一律禁止执行。修改节点期间禁止启动新的发送，"
                              "在途发送受保护机制约束（不会因等待超时被强制终止）。", "warn"))
        self.info_frame = QFrame()
        self.info_frame.setObjectName("Card")
        fl = QVBoxLayout(self.info_frame)
        fl.setContentsMargins(16, 12, 16, 12)
        self.info_label = QLabel()
        self.info_label.setWordWrap(True)
        fl.addWidget(self.info_label)
        layout.addWidget(self.info_frame)
        bar = QHBoxLayout()
        config_btn = QPushButton("配置 / 修改节点")
        config_btn.clicked.connect(self.open_config)
        bar.addWidget(config_btn)
        refresh = QPushButton("刷新")
        refresh.setProperty("btnKind", "secondary")
        refresh.clicked.connect(self.refresh)
        bar.addWidget(refresh)
        bar.addStretch(1)
        layout.addLayout(bar)
        layout.addWidget(hint("变更确认提示：修改节点 wxid 需在弹出的配置窗口中二次确认；"
                              "修改后与新节点不匹配的未完成任务将停止执行（历史记录保留不删除）。"
                              "本页面不提供第二个节点的任何配置入口。", "info"))
        layout.addStretch(1)

    def refresh(self):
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

    def open_config(self):
        self.win.open_node_config()
        self.refresh()