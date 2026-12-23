"""软件授权页（TP-UI-001 §5.8）：预留结构，未实现项明确标记。

真实授权服务尚未实现：本页所有授权状态均标记「开发测试状态/未接入」，
不得显示虚假的已授权结果。激活码输入/设备绑定/有效期/离线授权/服务器连接
均为预留展示，控件禁用并附说明。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
                               QFormLayout, QFrame)

from ..components.feedback import hint
from ..components.page_header import PageHeader
from ..styles import theme


def _card_frame(title_text):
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


class LicensePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 8)
        layout.setSpacing(theme.SPACING)
        header = PageHeader("软件授权", "授权管理（预留） · 当前为开发测试状态，未接入授权服务器")
        layout.addWidget(header)
        layout.addWidget(hint("一机一码授权服务器、离线 7 天授权、防时间回拨等功能尚未实现（后续阶段开发）。"
                              "本页面不显示任何虚假的已授权结果；当前版本以开发测试模式运行。", "warn"))
        card, cl = _card_frame("授权状态")
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        self.status_label = QLabel("开发测试状态（未授权验证，功能不受授权限制影响仅限开发测试用途）")
        form.addRow("授权状态", self.status_label)
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("激活码输入（尚未实现，禁用）")
        self.code_input.setEnabled(False)
        form.addRow("激活码", self.code_input)
        for label, text in [("设备绑定状态", "未接入（设备指纹绑定尚未实现）"),
                            ("授权有效期", "暂不可用（无授权记录）"),
                            ("离线授权状态", "未接入（离线 7 天授权尚未实现）"),
                            ("授权服务器连接", "未接入（授权服务器尚未开发，不发起连接）")]:
            lab = QLabel(text)
            lab.setEnabled(False)
            form.addRow(label, lab)
        cl.addLayout(form)
        layout.addWidget(card)
        activate = QPushButton("激活（尚未实现）")
        activate.setEnabled(False)
        activate.setToolTip("授权服务器尚未开发，激活功能将在后续阶段实现")
        layout.addWidget(activate)
        layout.addStretch(1)

    def refresh(self):
        # 真实授权服务接入后在此读取真实状态；当前固定为开发测试状态说明（非虚假授权结果）
        self.status_label.setText("开发测试状态（授权服务未接入，本版本不校验授权）")