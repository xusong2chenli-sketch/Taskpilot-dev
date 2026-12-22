"""统一左侧导航组件（TP-UI-001 §3）。

固定菜单结构：工作台｜任务中心（任务管理/发送计划/群配置管理）｜
数据中心（平台数据同步/发送记录/人工核验）｜系统管理（节点设置/软件授权/系统设置）。
后续新增功能必须沿用本结构，不允许各模块自行设计窗口风格。
"""
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton, QButtonGroup, QSizePolicy
from PySide6.QtCore import Signal, Qt

# (分区标题, [(页面key, 图标, 菜单文字)])
NAV_STRUCTURE = [
    ("", [("dashboard", "⌂", "工作台")]),
    ("任务中心", [("tasks", "☰", "任务管理"),
                  ("schedule", "◷", "发送计划"),
                  ("groups", "⊞", "群配置管理")]),
    ("数据中心", [("sync", "⇅", "平台数据同步"),
                  ("history", "≣", "发送记录"),
                  ("review", "✓", "人工核验")]),
    ("系统管理", [("node", "◉", "节点设置"),
                  ("license", "✦", "软件授权"),
                  ("settings", "⚙", "系统设置")]),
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
        brand = QLabel("TaskPilot")
        brand.setObjectName("SidebarBrand")
        slogan = QLabel("企业微信智能任务发送系统")
        slogan.setObjectName("SidebarSlogan")
        layout.addWidget(brand)
        layout.addWidget(slogan)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.buttons = {}
        for section, items in NAV_STRUCTURE:
            if section:
                lab = QLabel(section)
                lab.setObjectName("NavSection")
                layout.addWidget(lab)
            for key, icon, text in items:
                btn = QPushButton(f"{icon}  {text}")
                btn.setProperty("navItem", True)
                btn.setCheckable(True)
                btn.setCursor(Qt.PointingHandCursor)
                btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                self._group.addButton(btn)
                self.buttons[key] = btn
                layout.addWidget(btn)
                btn.clicked.connect(lambda checked=False, k=key: self.page_selected.emit(k))
        layout.addStretch(1)
        self.buttons["dashboard"].setChecked(True)

    def set_current(self, key: str) -> None:
        """程序化选中（不发 page_selected 信号，避免重复切换）。"""
        btn = self.buttons.get(key)
        if btn:
            btn.setChecked(True)