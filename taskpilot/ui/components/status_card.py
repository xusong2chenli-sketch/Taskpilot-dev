"""统一核心数据卡片组件（TP-UI-STD-002 §4，0.2.0 视觉重构）。

卡片数值必须由页面从真实数据源（SQLite 统计）填入，禁止固定假数据；
note 用于标注统计口径或「未接入/模拟数据」说明。
支持彩色图标块（左上角）和率值副文字。
"""
from PySide6.QtWidgets import QFrame, QVBoxLayout, QHBoxLayout, QLabel, QWidget
from PySide6.QtCore import Qt
from ..styles import theme


class StatusCard(QFrame):
    def __init__(self, title: str, note: str = "", parent=None,
                 icon_text: str = "", icon_kind: str = "primary"):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setMinimumWidth(140)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(6)
        # 第一行：图标块 + 标题
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        self._icon_label = None
        if icon_text:
            icon_widget = QWidget()
            kind_map = {
                "primary": "StatIconBlue",
                "success": "StatIconGreen",
                "danger": "StatIconRed",
                "warning": "StatIconOrange",
            }
            icon_widget.setObjectName(kind_map.get(icon_kind, "StatIconBlue"))
            icon_widget.setFixedSize(44, 44)
            il = QHBoxLayout(icon_widget)
            il.setContentsMargins(0, 0, 0, 0)
            self._icon_label = QLabel(icon_text)
            self._icon_label.setStyleSheet("color: #FFFFFF; font-size: 22px; background: transparent;")
            self._icon_label.setAlignment(Qt.AlignCenter)
            il.addWidget(self._icon_label)
            header.addWidget(icon_widget)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("CardTitle")
        header.addWidget(self.title_label, 1)
        layout.addLayout(header)
        # 数值行
        self.value_label = QLabel("—")
        self.value_label.setObjectName("CardValue")
        layout.addWidget(self.value_label)
        # 率值+备注行
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(8)
        self._rate_label = QLabel("")
        self._rate_label.setStyleSheet(f"color: {theme.SUCCESS}; font-size: 12px; font-weight: bold;")
        bottom.addWidget(self._rate_label)
        self.note_label = QLabel(note)
        self.note_label.setObjectName("CardNote")
        self.note_label.setWordWrap(True)
        bottom.addWidget(self.note_label, 1)
        layout.addLayout(bottom)

    def set_value(self, value, note: str = None, color: str = None, rate: str = None):
        self.value_label.setText(str(value))
        if note is not None:
            self.note_label.setText(note)
        if color:
            self.value_label.setStyleSheet(f"color: {color};")
        else:
            self.value_label.setStyleSheet("")
        if rate is not None:
            self._rate_label.setText(rate)
        else:
            self._rate_label.setText("")
