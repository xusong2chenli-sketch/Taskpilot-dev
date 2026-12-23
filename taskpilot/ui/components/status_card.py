"""统一核心数据卡片组件（TP-UI-STD-002 §4，视觉重构 V2→V3 对齐 HTML 原型）。

卡片数值必须由页面从真实数据源（SQLite 统计）填入，禁止固定假数据；
note 用于标注统计口径或「未接入/模拟数据」说明。
顶部 4px 色彩条 + 右侧 48×48 半透明彩色图标块（HTML 原型 stat-icon）。
"""
from PySide6.QtWidgets import QFrame, QVBoxLayout, QHBoxLayout, QLabel, QGraphicsDropShadowEffect
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from ..styles import theme


class StatusCard(QFrame):
    def __init__(self, title: str, note: str = "", parent=None,
                 icon_text: str = "", icon_kind: str = "primary"):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setMinimumWidth(160)

        # 卡片阴影（匹配 HTML 原型 box-shadow: 0 2px 8px rgba(0,0,0,0.06)）
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(12)
        shadow.setOffset(0, 2)
        shadow.setColor(QColor(0, 0, 0, 15))
        self.setGraphicsEffect(shadow)

        color_map = {
            "primary": theme.PRIMARY,
            "success": theme.SUCCESS,
            "danger": theme.DANGER,
            "warning": theme.WARNING,
        }
        self._accent_color = color_map.get(icon_kind, theme.PRIMARY)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 0, 14, 8)
        layout.setSpacing(0)

        # 顶部色彩装饰条（3px）
        self._color_bar = QFrame()
        self._color_bar.setFixedHeight(3)
        self._color_bar.setStyleSheet(
            f"background: {self._accent_color}; "
            f"border-radius: {theme.RADIUS}px {theme.RADIUS}px 0 0;"
        )
        layout.addWidget(self._color_bar)

        # 内容区（紧凑布局）
        body = QVBoxLayout()
        body.setContentsMargins(0, 6, 0, 0)
        body.setSpacing(2)

        # 标题行（标题 + 右侧图标块）
        title_row = QHBoxLayout()
        title_row.setSpacing(0)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("CardTitle")
        title_row.addWidget(self.title_label, 1)
        # 右侧 28×28 半透明彩色图标块（紧凑版）
        self._icon_block = QLabel(icon_text or "")
        self._icon_block.setFixedSize(28, 28)
        self._icon_block.setAlignment(Qt.AlignCenter)
        self._icon_block.setStyleSheet(
            f"background: {self._accent_color}; color: rgba(255,255,255,0.85); "
            f"font-size: 16px; font-weight: bold; border-radius: 8px;"
        )
        title_row.addWidget(self._icon_block)
        body.addLayout(title_row)

        # 数值（28px，紧凑版）
        self.value_label = QLabel("—")
        self.value_label.setObjectName("CardValue")
        self.value_label.setStyleSheet("font-size: 28px; font-weight: 800;")
        body.addWidget(self.value_label)

        # 率值+备注行（隐藏备注，节省空间）
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(6)
        self._rate_label = QLabel("")
        self._rate_label.setStyleSheet(
            f"color: {theme.SUCCESS}; font-size: 12px; font-weight: bold;"
        )
        bottom.addWidget(self._rate_label)
        self.note_label = QLabel("")
        self.note_label.setObjectName("CardNote")
        self.note_label.setWordWrap(True)
        self.note_label.setVisible(False)
        bottom.addWidget(self.note_label, 1)
        body.addLayout(bottom)

        layout.addLayout(body)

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
