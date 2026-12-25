"""统一左侧导航组件（TP-UI-STD-002 §3，0.2.0 视觉重构）。

扁平8项菜单（无分区标题，对齐参考图）：工作台/任务管理/发送计划/群配置管理/
平台数据同步/发送记录/人工核验/节点设置/软件授权/系统设置。
底部独立授权状态卡+版本号。
后续新增功能必须沿用本结构，不允许各模块自行设计窗口风格。
"""
import os

from PySide6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QPushButton,
                                QButtonGroup, QSizePolicy, QHBoxLayout)
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QPainter, QColor, QPixmap

from ...config import resource_path

# (页面key, 图标, 菜单文字)
NAV_ITEMS = [
    ("dashboard", "📊", "工作台"),
    ("tasks",     "📋", "任务管理"),
    ("schedule",  "📅", "发送计划"),
    ("groups",    "👥", "群配置管理"),
    ("sync",      "🔄", "平台数据同步"),
    ("history",   "📝", "发送记录"),
    ("review",    "✅", "人工核验"),
    ("node",      "🖥️", "节点设置"),
    ("license",   "🔑", "软件授权"),
    ("settings",  "⚙️", "系统设置"),
]


class Sidebar(QWidget):
    page_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(200)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        # 品牌
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(20, 24, 20, 6)
        brand_row.setSpacing(8)
        brand_icon = QLabel()
        logo_path = resource_path(os.path.join("assets", "logo_mark.png"))
        if os.path.exists(logo_path):
            pm = QPixmap(logo_path).scaled(26, 26, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            brand_icon.setPixmap(pm)
        else:
            brand_icon.setText("✈️")
        brand_icon.setStyleSheet("background: transparent;")
        brand_text = QLabel("TaskPilot")
        brand_text.setObjectName("SidebarBrand")
        brand_text.setStyleSheet("font-size: 18px; font-weight: 800; color: #FFFFFF; background: transparent; letter-spacing: 2px; padding: 0;")
        brand_row.addWidget(brand_icon)
        brand_row.addWidget(brand_text)
        brand_row.addStretch(1)
        layout.addLayout(brand_row)
        slogan = QLabel("企业微信智能任务发送系统")
        slogan.setObjectName("SidebarSlogan")
        slogan.setStyleSheet("padding: 0 20px 18px 20px;")
        layout.addWidget(slogan)
        # 导航按钮
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.buttons = {}
        for key, icon, text in NAV_ITEMS:
            btn = QPushButton()
            btn.setProperty("navItem", True)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            # 图标和文字分开，图标用更大的字号
            btn_layout = QHBoxLayout(btn)
            btn_layout.setContentsMargins(24, 12, 24, 12)
            btn_layout.setSpacing(8)
            icon_label = QLabel(icon)
            icon_label.setProperty("navIcon", True)
            icon_label.setStyleSheet("color: #FFFFFF;")
            text_label = QLabel(text)
            text_label.setProperty("navText", True)
            btn_layout.addWidget(icon_label)
            btn_layout.addWidget(text_label, 1)
            self._group.addButton(btn)
            self.buttons[key] = btn
            layout.addWidget(btn)
            btn.clicked.connect(lambda checked=False, k=key: self.page_selected.emit(k))
        # 弹性空间
        layout.addStretch(1)
        # 底部授权状态卡（独立区域，不影响导航）
        self._license_widget = QWidget()
        self._license_widget.setObjectName("SidebarLicense")
        lic_layout = QVBoxLayout(self._license_widget)
        lic_layout.setContentsMargins(14, 10, 14, 8)
        lic_layout.setSpacing(2)
        # 盾牌+标题
        lic_header = QHBoxLayout()
        lic_header.setContentsMargins(0, 0, 0, 0)
        lic_header.setSpacing(6)
        shield = QLabel("🛡")
        shield.setStyleSheet("font-size: 16px; background: transparent; color: #FFFFFF;")
        self._license_title = QLabel("开发测试版")
        self._license_title.setObjectName("SidebarLicenseTitle")
        lic_header.addWidget(shield)
        lic_header.addWidget(self._license_title)
        lic_header.addStretch(1)
        lic_layout.addLayout(lic_header)
        self._license_date = QLabel("授权状态：未接入")
        self._license_date.setObjectName("SidebarLicenseInfo")
        lic_layout.addWidget(self._license_date)
        self._license_days = QLabel("正式授权服务尚未接入")
        self._license_days.setObjectName("SidebarLicenseInfo")
        lic_layout.addWidget(self._license_days)
        layout.addWidget(self._license_widget)
        # 版本号
        from ...config import APP_VERSION
        self._version_label = QLabel(f"v{APP_VERSION}")
        self._version_label.setObjectName("SidebarVersion")
        self._version_label.setAlignment(Qt.AlignCenter)
        self._version_label.setContentsMargins(0, 4, 0, 8)
        layout.addWidget(self._version_label)
        # 直接设置侧栏样式（最高优先级，不受全局 stylesheet 干扰）
        self.setStyleSheet("""
            QWidget#Sidebar {
                background: #0D2B6B;
            }
            QLabel {
                color: #FFFFFF;
                background: transparent;
            }
            QLabel[navIcon="true"] {
                font-size: 22px;
                font-weight: bold;
                min-width: 28px;
            }
            QLabel[navText="true"] {
                font-size: 13px;
                font-weight: 400;
            }
            QPushButton[navItem="true"] {
                border: 0;
                border-radius: 0;
                background: transparent;
            }
            QPushButton[navItem="true"]:hover {
                background: rgba(255,255,255,0.08);
            }
            QPushButton[navItem="true"]:checked {
                background: #1E56C8;
            }
            QPushButton[navItem="true"]:checked QLabel {
                font-weight: 700;
            }
        """)
        self.setAutoFillBackground(True)
        # 默认选中工作台
        self.buttons["dashboard"].setChecked(True)

    def paintEvent(self, event):
        """强制绘制深蓝色背景（QWidget 默认不绘制 QSS background 属性）。"""
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0D2B6B"))
        painter.end()
        super().paintEvent(event)

    def set_current(self, key: str) -> None:
        """程序化选中（不发 page_selected 信号，避免重复切换）。"""
        btn = self.buttons.get(key)
        if btn:
            btn.setChecked(True)

    def set_license_info(self, title: str = None, date_text: str = None,
                         days_text: str = None) -> None:
        """更新底部授权卡信息（由 MainWindow 调用，传入真实授权状态）。"""
        if title is not None:
            self._license_title.setText(title)
        if date_text is not None:
            self._license_date.setText(date_text)
        if days_text is not None:
            self._license_days.setText(days_text)
