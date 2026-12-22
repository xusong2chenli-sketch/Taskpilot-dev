"""统一主题样式（TP-UI-001 §2/§6，正式版 UI 长期设计基准）。

浅色商务风格：主色蓝、背景浅灰白、工作区白、文字深灰、次要文字中灰、
成功绿、警告橙、失败红、边框浅灰。统一圆角/间距/字体/按钮尺寸。
所有页面必须使用本文件的颜色常量与 build_qss()，不得各自另写一套风格。
"""

# ---- 颜色常量（全应用唯一来源） ----
PRIMARY = "#2878C8"          # 主色蓝（主按钮/选中态/链接）
PRIMARY_DARK = "#1E5FA0"     # 主色加深（按压/悬停）
PRIMARY_LIGHT = "#E8F1FB"    # 主色浅底（信息条/选中背景）
BG = "#F5F7FA"               # 全局背景浅灰白
WORKSPACE = "#FFFFFF"        # 工作区白
SIDEBAR_BG = "#FFFFFF"       # 侧边导航底色
TEXT = "#2B3440"             # 主文字深灰
TEXT_SECONDARY = "#6B7683"   # 次要文字中灰
BORDER = "#E3E8EF"           # 边框浅灰
SUCCESS = "#2E9E5B"          # 成功绿
SUCCESS_BG = "#E6F5EC"
WARNING = "#D98A00"          # 警告橙
WARNING_BG = "#FFF3D8"
DANGER = "#D64545"           # 失败红
DANGER_BG = "#FBEAEA"
NEUTRAL = "#8A94A0"          # 普通灰
NEUTRAL_BG = "#F0F2F5"

# TP-UI-003 §11：左侧深蓝导航（用户确认视觉稿）
SIDEBAR_DARK = "#1D2B4F"         # 深蓝底
SIDEBAR_DARK_HOVER = "#27395F"   # 悬停
SIDEBAR_DARK_ACTIVE = "#2E4370"  # 选中底
SIDEBAR_TEXT = "#C6D2E6"         # 导航文字浅灰蓝
SIDEBAR_TEXT_DIM = "#7E8CA8"     # 分区标题
SIDEBAR_ACCENT = "#5B8DEF"       # 选中高亮条/品牌

FONT_FAMILY = '"Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif'
RADIUS = 6                   # 统一圆角
BUTTON_HEIGHT = 32           # 统一按钮高度
INPUT_HEIGHT = 30            # 统一输入框高度
TABLE_ROW_HEIGHT = 30        # 统一表格行高
SPACING = 12                 # 统一内容间距

# 状态 → 颜色类别（成功绿/等待橙/失败红/普通灰，§6）
STATUS_KIND = {
    "pending": "warning", "retry_wait": "warning", "needs_review": "warning",
    "sending": "primary",
    "simulated": "success", "completed": "success",
    "failed": "danger",
    "paused": "neutral", "stopped": "neutral", "cancelled": "neutral",
}

KIND_COLORS = {
    "primary": (PRIMARY, PRIMARY_LIGHT),
    "success": (SUCCESS, SUCCESS_BG),
    "warning": (WARNING, WARNING_BG),
    "danger": (DANGER, DANGER_BG),
    "neutral": (TEXT_SECONDARY, NEUTRAL_BG),
}


def build_qss() -> str:
    """全局 QSS：MainWindow.apply_theme() 一次性应用，页面不再另写整体风格。"""
    return f"""
* {{ font-family: {FONT_FAMILY}; font-size: 13px; color: {TEXT}; }}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget#Workspace {{ background: {WORKSPACE}; }}

/* ---- 侧边导航（TP-UI-003 §11：深蓝底、选中高亮） ---- */
QWidget#Sidebar {{ background: {SIDEBAR_DARK}; border-right: 1px solid {SIDEBAR_DARK}; }}
QLabel#SidebarBrand {{ font-size: 18px; font-weight: bold; color: #FFFFFF; padding: 18px 16px 4px 16px; }}
QLabel#SidebarSlogan {{ color: {SIDEBAR_TEXT_DIM}; font-size: 11px; padding: 0 16px 10px 16px; }}
QLabel#NavSection {{ color: {SIDEBAR_TEXT_DIM}; font-size: 11px; font-weight: bold; padding: 12px 16px 4px 16px; }}
QPushButton[navItem="true"] {{
    text-align: left; padding: 9px 16px; border: 0; border-radius: 0;
    background: transparent; color: {SIDEBAR_TEXT}; font-size: 13px;
}}
QPushButton[navItem="true"]:hover {{ background: {SIDEBAR_DARK_HOVER}; color: #FFFFFF; }}
QPushButton[navItem="true"]:checked {{
    background: {SIDEBAR_DARK_ACTIVE}; color: #FFFFFF; font-weight: bold;
    border-left: 3px solid {SIDEBAR_ACCENT};
}}

/* ---- 顶部状态栏 ---- */
QWidget#TopBar {{ background: {WORKSPACE}; border-bottom: 1px solid {BORDER}; }}
QScrollArea#TopBarScroll {{ background: {WORKSPACE}; border: 0; }}
QWidget#TopBarContent {{ background: {WORKSPACE}; }}
QScrollArea#TopBarScroll QScrollBar:horizontal {{ height: 6px; background: {WORKSPACE}; }}
QScrollArea#TopBarScroll QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 3px; }}
QLabel#TopBarTitle {{ font-size: 16px; font-weight: bold; color: {TEXT}; }}
QLabel#TopBarChip {{ color: {TEXT_SECONDARY}; font-size: 12px; padding: 4px 10px;
    background: {NEUTRAL_BG}; border-radius: 4px; }}
QLabel#TopBarChipWarn {{ color: {WARNING}; font-size: 12px; padding: 4px 10px;
    background: {WARNING_BG}; border-radius: 4px; }}
/* TP-UI-003 §3.1/§11：运行模式醒目徽标（模拟=橙底，真实只读=蓝底）与平台独立状态 */
QLabel#TopBarChipMode {{ color: #9B5B00; font-size: 12px; font-weight: bold; padding: 4px 10px;
    background: {WARNING_BG}; border: 1px solid {WARNING}; border-radius: 4px; }}
QLabel#TopBarChipReal {{ color: {PRIMARY_DARK}; font-size: 12px; font-weight: bold; padding: 4px 10px;
    background: {PRIMARY_LIGHT}; border: 1px solid {PRIMARY}; border-radius: 4px; }}
QLabel#TopBarChipOk {{ color: {SUCCESS}; font-size: 12px; padding: 4px 10px;
    background: {SUCCESS_BG}; border-radius: 4px; }}
QLabel#TopBarChipErr {{ color: {DANGER}; font-size: 12px; padding: 4px 10px;
    background: {DANGER_BG}; border-radius: 4px; }}
QLabel#TopBarTime {{ color: {TEXT_SECONDARY}; font-size: 12px; padding: 4px 6px; }}

/* ---- 进度条（TP-UI-003 §4 统一圆角/主色） ---- */
QProgressBar {{ background: {NEUTRAL_BG}; border: 1px solid {BORDER}; border-radius: {RADIUS}px;
    min-height: 14px; max-height: 18px; text-align: center; color: {TEXT}; font-size: 11px; }}
QProgressBar::chunk {{ background: {PRIMARY}; border-radius: {RADIUS - 1}px; }}

/* ---- 按钮（主/次/危险，统一高度） ---- */
QPushButton {{
    background: {PRIMARY}; color: white; border: 0; border-radius: {RADIUS}px;
    min-height: {BUTTON_HEIGHT}px; padding: 0 16px; font-size: 13px;
}}
QPushButton:hover {{ background: {PRIMARY_DARK}; }}
QPushButton:pressed {{ background: {PRIMARY_DARK}; }}
QPushButton:disabled {{ background: {NEUTRAL_BG}; color: {NEUTRAL}; }}
QPushButton[btnKind="secondary"] {{ background: {NEUTRAL_BG}; color: {TEXT}; border: 1px solid {BORDER}; }}
QPushButton[btnKind="secondary"]:hover {{ background: {BORDER}; }}
QPushButton[btnKind="danger"] {{ background: {DANGER}; color: white; }}
QPushButton[btnKind="danger"]:hover {{ background: #B93A3A; }}

/* ---- 输入控件（统一高度） ---- */
QLineEdit, QComboBox, QSpinBox, QDateTimeEdit {{
    background: {WORKSPACE}; border: 1px solid {BORDER}; border-radius: {RADIUS}px;
    min-height: {INPUT_HEIGHT}px; padding: 0 8px; selection-background-color: {PRIMARY};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateTimeEdit:focus {{ border: 1px solid {PRIMARY}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ background: {NEUTRAL_BG}; color: {NEUTRAL}; }}
QTextEdit {{ background: {WORKSPACE}; border: 1px solid {BORDER}; border-radius: {RADIUS}px; }}
QComboBox::drop-down {{ border: 0; width: 22px; }}
QCheckBox {{ spacing: 6px; }}

/* ---- 表格（统一行高/表头） ---- */
QTableWidget, QTableView {{
    background: {WORKSPACE}; border: 1px solid {BORDER}; border-radius: {RADIUS}px;
    gridline-color: {BORDER}; alternate-background-color: #FAFBFC;
}}
QHeaderView::section {{
    background: {NEUTRAL_BG}; color: {TEXT_SECONDARY}; font-weight: bold;
    border: 0; border-bottom: 1px solid {BORDER}; padding: 6px 8px;
}}
QTableWidget::item {{ padding: 4px 8px; }}
QTableWidget::item:selected {{ background: {PRIMARY_LIGHT}; color: {TEXT}; }}

/* ---- 页面标题/卡片/提示 ---- */
QLabel#PageTitle {{ font-size: 18px; font-weight: bold; color: {TEXT}; padding: 4px 0; }}
QLabel#PageSubtitle {{ color: {TEXT_SECONDARY}; font-size: 12px; }}
QFrame#Card {{ background: {WORKSPACE}; border: 1px solid {BORDER}; border-radius: {RADIUS}px; }}
QLabel#CardTitle {{ color: {TEXT_SECONDARY}; font-size: 12px; }}
QLabel#CardValue {{ font-size: 26px; font-weight: bold; color: {TEXT}; }}
QLabel#CardNote {{ color: {TEXT_SECONDARY}; font-size: 11px; }}
QLabel#HintInfo {{ color: {PRIMARY_DARK}; background: {PRIMARY_LIGHT}; padding: 8px; border-radius: {RADIUS}px; }}
QLabel#HintWarn {{ color: #9B5B00; background: {WARNING_BG}; padding: 8px; border-radius: {RADIUS}px; }}
QLabel#HintError {{ color: {DANGER}; background: {DANGER_BG}; padding: 8px; border-radius: {RADIUS}px; }}
QLabel#EmptyState {{ color: {TEXT_SECONDARY}; font-size: 13px; padding: 18px; }}
QLabel#LoadingState {{ color: {PRIMARY}; font-size: 13px; padding: 18px; }}

/* ---- 状态标签 ---- */
QLabel[badge="success"] {{ color: {SUCCESS}; background: {SUCCESS_BG}; border-radius: 4px; padding: 2px 8px; }}
QLabel[badge="warning"] {{ color: {WARNING}; background: {WARNING_BG}; border-radius: 4px; padding: 2px 8px; }}
QLabel[badge="danger"] {{ color: {DANGER}; background: {DANGER_BG}; border-radius: 4px; padding: 2px 8px; }}
QLabel[badge="primary"] {{ color: {PRIMARY}; background: {PRIMARY_LIGHT}; border-radius: 4px; padding: 2px 8px; }}
QLabel[badge="neutral"] {{ color: {TEXT_SECONDARY}; background: {NEUTRAL_BG}; border-radius: 4px; padding: 2px 8px; }}

/* ---- 滚动条/分组框/菜单 ---- */
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: {RADIUS}px; margin-top: 10px; padding-top: 6px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {TEXT_SECONDARY}; }}
QStatusBar {{ background: {WORKSPACE}; border-top: 1px solid {BORDER}; color: {TEXT_SECONDARY}; }}
QMenu {{ background: {WORKSPACE}; border: 1px solid {BORDER}; }}
QMenu::item {{ padding: 6px 24px; }}
QMenu::item:selected {{ background: {PRIMARY_LIGHT}; color: {PRIMARY}; }}
"""


def apply_theme(widget) -> None:
    """对窗口一次性应用统一主题（MainWindow 调用；子页面继承，不重复设置）。"""
    widget.setStyleSheet(build_qss())