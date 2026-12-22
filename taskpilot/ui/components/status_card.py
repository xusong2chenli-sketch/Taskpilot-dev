"""统一核心数据卡片组件（TP-UI-001 §4）。

卡片数值必须由页面从真实数据源（SQLite 统计）填入，禁止固定假数据；
note 用于标注统计口径或「未接入/模拟数据」说明。
"""
from PySide6.QtWidgets import QFrame, QVBoxLayout, QLabel
from PySide6.QtCore import Qt


class StatusCard(QFrame):
    def __init__(self, title: str, note: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setMinimumWidth(128)  # 五卡片+侧栏在 1024 宽窗口下仍可完整显示
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("CardTitle")
        self.value_label = QLabel("—")
        self.value_label.setObjectName("CardValue")
        self.note_label = QLabel(note)
        self.note_label.setObjectName("CardNote")
        self.note_label.setWordWrap(True)
        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.note_label)

    def set_value(self, value, note: str = None, color: str = None):
        self.value_label.setText(str(value))
        if note is not None:
            self.note_label.setText(note)
        if color:
            self.value_label.setStyleSheet(f"color: {color};")
        else:
            self.value_label.setStyleSheet("")