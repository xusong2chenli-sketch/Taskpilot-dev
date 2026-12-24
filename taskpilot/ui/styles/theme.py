"""统一主题样式（TP-UI-STD-002 §3，0.2.0 视觉重构基准）。

深蓝色侧边导航 + 浅蓝白工作区 + 白色卡片。
主色蓝、成功绿、警告橙、失败红、文字深蓝灰。
统一圆角/间距/字体/按钮尺寸，所有页面必须使用本文件的颜色常量与 build_qss()。
"""

# ---- 颜色常量（全应用唯一来源，TP-UI-STD-002 参考图实测） ----

# 侧栏深蓝渐变
SIDEBAR_BG_TOP = "#0D2B6B"
SIDEBAR_BG_BOTTOM = "#071A42"
SIDEBAR_ACTIVE = "#1E56C8"       # 选中项高亮底（参考图亮蓝）
SIDEBAR_TEXT = "#E8EDFF"         # 导航文字（高亮白蓝）
SIDEBAR_TEXT_DIM = "#B0BDD8"     # 分区标题/次要
SIDEBAR_ACCENT = "#5B8DEF"       # 选中高亮条

# 主色与状态色
PRIMARY = "#1E6AFE"              # 主色蓝（按钮/链接/选中态）
PRIMARY_DARK = "#1858D6"         # 按压/悬停
PRIMARY_LIGHT = "#E0ECFF"        # 浅底（信息条/选中背景）
SUCCESS = "#13B761"              # 成功绿
SUCCESS_BG = "#E6F9EE"
WARNING = "#E58A00"              # 警告橙
WARNING_BG = "#FFF3D8"
DANGER = "#E5484D"               # 失败红
DANGER_BG = "#FDECEC"
NEUTRAL = "#8A94A0"              # 普通灰
NEUTRAL_BG = "#F0F2F5"

# 工作区背景
APP_BG = "#EEF3FF"               # 全局底色（浅蓝白）
WORKSPACE = "#FFFFFF"            # 卡片白
BG = APP_BG                      # 别名兼容旧代码

# 卡片标题蓝
CARD_HEADER_BLUE = "#2958DA"     # 进度卡/统计卡标题蓝

# 文字
TEXT = "#1B2A4A"                 # 主文字深蓝
TEXT_SECONDARY = "#5C6B8A"       # 次要文字

# 边框
BORDER = "#D6DFF0"               # 浅蓝灰边框

# 模拟运行胶囊
MODE_PILL_BG = "#BBFFF2"
MODE_PILL_TEXT = "#0A6B5C"

# 底部操作栏
BOTTOM_BAR = "#EAF0FE"

# 卡片浅底
CARD_BG = "#F7FBFE"

# 内容区底
CONTENT_BG = "#D9E5FF"

# ---- 统一色值字典（测试与外部以 dict 方式访问） ----
THEME = {
    "SIDEBAR_BG_TOP": SIDEBAR_BG_TOP,
    "SIDEBAR_BG_BOTTOM": SIDEBAR_BG_BOTTOM,
    "SIDEBAR_ACTIVE": SIDEBAR_ACTIVE,
    "SIDEBAR_TEXT": SIDEBAR_TEXT,
    "SIDEBAR_TEXT_DIM": SIDEBAR_TEXT_DIM,
    "SIDEBAR_ACCENT": SIDEBAR_ACCENT,
    "PRIMARY": PRIMARY,
    "PRIMARY_DARK": PRIMARY_DARK,
    "PRIMARY_LIGHT": PRIMARY_LIGHT,
    "SUCCESS": SUCCESS,
    "SUCCESS_BG": SUCCESS_BG,
    "WARNING": WARNING,
    "WARNING_BG": WARNING_BG,
    "DANGER": DANGER,
    "DANGER_BG": DANGER_BG,
    "NEUTRAL": NEUTRAL,
    "NEUTRAL_BG": NEUTRAL_BG,
    "APP_BG": APP_BG,
    "WORKSPACE": WORKSPACE,
    "CARD_HEADER_BLUE": CARD_HEADER_BLUE,
    "TEXT": TEXT,
    "TEXT_SECONDARY": TEXT_SECONDARY,
    "TEXT_DISABLED": TEXT_SECONDARY,
    "BORDER": BORDER,
    "CARD_BG": CARD_BG,
    "PAGE_BG": APP_BG,
    "CONTENT_BG": CONTENT_BG,
    "BOTTOM_BAR": BOTTOM_BAR,
    "MODE_PILL_BG": MODE_PILL_BG,
    "MODE_PILL_TEXT": MODE_PILL_TEXT,
}

# ---- 兼容旧常量别名（不破坏既有 import） ----
SIDEBAR_DARK = SIDEBAR_BG_TOP
SIDEBAR_DARK_HOVER = "#1A4494"
SIDEBAR_DARK_ACTIVE = SIDEBAR_ACTIVE

FONT_FAMILY = '"Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif'
RADIUS = 10                  # 统一圆角（TP-UI-STD-002）
BUTTON_HEIGHT = 36           # 统一按钮高度
INPUT_HEIGHT = 34            # 统一输入框高度
TABLE_ROW_HEIGHT = 38        # 统一表格行高
SPACING = 14                 # 统一内容间距

# 状态 → 颜色类别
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
QMainWindow, QDialog {{ background: {APP_BG}; }}
QWidget#Workspace {{ background: {WORKSPACE}; }}

/* ---- 侧边导航（TP-UI-STD-002：深蓝底、选中高亮） ---- */
QWidget#Sidebar {{
    background: {SIDEBAR_BG_TOP};
    border-right: 1px solid {SIDEBAR_BG_BOTTOM};
}}
QLabel#SidebarBrand {{ font-size: 20px; font-weight: 800; color: #FFFFFF; padding: 24px 20px 6px 20px; letter-spacing: 2px; }}
QLabel#SidebarSlogan {{ color: {SIDEBAR_TEXT_DIM}; font-size: 11px; padding: 0 20px 18px 20px; }}
QLabel#NavSection {{ color: {SIDEBAR_TEXT_DIM}; font-size: 11px; font-weight: bold; padding: 14px 16px 4px 16px; }}
QPushButton[navItem="true"] {{
    text-align: left; padding: 12px 24px; border: 0; border-radius: 0;
    background: transparent; color: #FFFFFF; font-size: 13px; font-weight: 400;
}}
QPushButton[navItem="true"]:hover {{ background: rgba(255,255,255,0.08); color: #FFFFFF; }}
QPushButton[navItem="true"]:checked {{
    background: {SIDEBAR_ACTIVE}; color: #FFFFFF; font-weight: 700;
    border: 0;
}}
/* 底部授权卡 */
QWidget#SidebarLicense {{
    background: rgba(255,255,255,0.06);
    border-top: 1px solid rgba(255,255,255,0.10);
    border-radius: 0;
}}
QLabel#SidebarLicenseTitle {{ color: #FFFFFF; font-size: 12px; font-weight: bold; }}
QLabel#SidebarLicenseInfo {{ color: {SIDEBAR_TEXT}; font-size: 11px; }}
QLabel#SidebarVersion {{ color: {SIDEBAR_TEXT_DIM}; font-size: 10px; }}

/* ---- 顶部状态栏（TP-UI-STD-002 §2：浅蓝底、分组） ---- */
QWidget#TopBar {{
    background: #FFFFFF;
    border-bottom: 1px solid {BORDER};
}}
QScrollArea#TopBarScroll {{ background: transparent; border: 0; }}
QWidget#TopBarContent {{ background: transparent; }}
QScrollArea#TopBarScroll QScrollBar:horizontal {{ height: 6px; background: transparent; }}
QScrollArea#TopBarScroll QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 3px; }}
QLabel#TopBarTitle {{ font-size: 15px; font-weight: bold; color: {TEXT}; }}
QLabel#TopBarSubtitle {{ color: {TEXT_SECONDARY}; font-size: 11px; }}
QLabel#TopBarChip {{ color: {TEXT_SECONDARY}; font-size: 11px; padding: 3px 8px;
    background: rgba(255,255,255,0.7); border: 1px solid {BORDER}; border-radius: 4px; }}
QLabel#TopBarChipWarn {{ color: {WARNING}; font-size: 11px; padding: 3px 8px;
    background: {WARNING_BG}; border: 1px solid {WARNING}; border-radius: 4px; }}
QLabel#TopBarChipMode {{ color: {MODE_PILL_TEXT}; font-size: 11px; font-weight: bold; padding: 3px 10px;
    background: {MODE_PILL_BG}; border: 1px solid #7EDDC8; border-radius: 12px; }}
QLabel#TopBarChipReal {{ color: {PRIMARY_DARK}; font-size: 11px; font-weight: bold; padding: 3px 8px;
    background: {PRIMARY_LIGHT}; border: 1px solid {PRIMARY}; border-radius: 4px; }}
QLabel#TopBarChipOk {{ color: {SUCCESS}; font-size: 11px; padding: 3px 8px;
    background: {SUCCESS_BG}; border: 1px solid {SUCCESS}; border-radius: 4px; }}
QLabel#TopBarChipErr {{ color: {DANGER}; font-size: 11px; padding: 3px 8px;
    background: {DANGER_BG}; border: 1px solid {DANGER}; border-radius: 4px; }}
QLabel#TopBarTime {{ color: {TEXT_SECONDARY}; font-size: 12px; font-weight: 500; padding: 2px 4px; }}
/* TP-NOTIFY-001：通知铃铛与未读徽标 */
QPushButton#TopBarBell {{ border: none; background: transparent; font-size: 16px; padding: 2px 6px; }}
QPushButton#TopBarBell:hover {{ background: rgba(255,255,255,0.65); border-radius: 6px; }}
QLabel#TopBarBellBadge {{ color: #FFFFFF; background: {DANGER}; font-size: 10px; font-weight: bold;
    border-radius: 8px; padding: 1px 5px; margin-left: -6px; margin-top: -8px; }}

/* ---- 进度条（TP-UI-STD-002：粗圆角进度条） ---- */
QProgressBar {{
    background: {NEUTRAL_BG}; border: 1px solid {BORDER}; border-radius: 8px;
    min-height: 18px; max-height: 22px; text-align: center; color: {TEXT}; font-size: 11px;
}}
QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
    stop:0 {PRIMARY}, stop:1 {SUCCESS}); border-radius: 7px; }}

/* ---- 按钮（主/次/危险/成功，统一高度 36px） ---- */
QPushButton {{
    background: {PRIMARY}; color: white; border: 0; border-radius: {RADIUS}px;
    min-height: {BUTTON_HEIGHT}px; padding: 0 18px; font-size: 13px; font-weight: 500;
}}
QPushButton:hover {{ background: {PRIMARY_DARK}; }}
QPushButton:pressed {{ background: {PRIMARY_DARK}; }}
QPushButton:disabled {{ background: {NEUTRAL_BG}; color: {NEUTRAL}; }}
QPushButton[btnKind="secondary"] {{
    background: #FFFFFF; color: {TEXT}; border: 1px solid {BORDER};
}}
QPushButton[btnKind="secondary"]:hover {{ background: {APP_BG}; }}
QPushButton[btnKind="danger"] {{ background: {DANGER}; color: white; }}
QPushButton[btnKind="danger"]:hover {{ background: #C93A3F; }}
QPushButton[btnKind="success"] {{ background: {SUCCESS}; color: white; }}
QPushButton[btnKind="success"]:hover {{ background: #0FA055; }}

/* ---- 输入控件（统一高度 34px） ---- */
QLineEdit, QComboBox, QSpinBox, QDateTimeEdit {{
    background: {WORKSPACE}; border: 1px solid {BORDER}; border-radius: {RADIUS}px;
    min-height: {INPUT_HEIGHT}px; padding: 0 10px; selection-background-color: {PRIMARY};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateTimeEdit:focus {{ border: 1px solid {PRIMARY}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ background: {NEUTRAL_BG}; color: {NEUTRAL}; }}
QTextEdit {{ background: {WORKSPACE}; border: 1px solid {BORDER}; border-radius: {RADIUS}px; }}
QComboBox::drop-down {{ border: 0; width: 22px; }}
QCheckBox {{ spacing: 6px; }}

/* ---- 表格（统一行高 38px/表头蓝底） ---- */
QTableWidget, QTableView {{
    background: {WORKSPACE}; border: 1px solid {BORDER}; border-radius: {RADIUS}px;
    gridline-color: {BORDER}; alternate-background-color: #F7FAFF;
}}
QHeaderView::section {{
    background: #E8EFF8; color: {TEXT_SECONDARY}; font-weight: bold;
    border: 0; border-bottom: 2px solid {BORDER}; padding: 8px 10px;
}}
QTableWidget::item {{ padding: 6px 10px; }}
QTableWidget::item:selected {{ background: {PRIMARY_LIGHT}; color: {TEXT}; }}

/* ---- 页面标题/卡片/提示 ---- */
QLabel#PageTitle {{ font-size: 18px; font-weight: bold; color: {TEXT}; padding: 4px 0; }}
QLabel#PageSubtitle {{ color: {TEXT_SECONDARY}; font-size: 12px; padding-bottom: 6px; }}
QFrame#Card {{
    background: {CARD_BG}; border: 1px solid {BORDER}; border-radius: {RADIUS}px;
    padding: 0;
    border-bottom: 3px solid rgba(0,0,0,0.06);
    border-right: 3px solid rgba(0,0,0,0.04);
}}
QFrame#CardBlueHeader {{
    background: {CARD_HEADER_BLUE}; border-radius: {RADIUS}px {RADIUS}px 0 0;
}}
QLabel#CardTitle {{ color: {TEXT_SECONDARY}; font-size: 13px; font-weight: 500; }}
QLabel#CardValue {{ font-size: 52px; font-weight: 900; color: {TEXT}; padding: 4px 0; line-height: 1; }}
QLabel#CardNote {{ color: {TEXT_SECONDARY}; font-size: 11px; }}
QLabel#CardHeaderWhite {{ color: #FFFFFF; font-size: 14px; font-weight: bold; }}
QLabel#HintInfo {{ color: {PRIMARY_DARK}; background: {PRIMARY_LIGHT}; padding: 10px; border-radius: {RADIUS}px; }}
QLabel#HintWarn {{ color: #9B5B00; background: {WARNING_BG}; padding: 10px; border-radius: {RADIUS}px; }}
QLabel#HintError {{ color: {DANGER}; background: {DANGER_BG}; padding: 10px; border-radius: {RADIUS}px; }}
QLabel#EmptyState {{ color: {TEXT_SECONDARY}; font-size: 13px; padding: 24px; }}
QLabel#LoadingState {{ color: {PRIMARY}; font-size: 13px; padding: 24px; }}

/* ---- 状态标签（统一圆角药丸） ---- */
QLabel[badge="success"] {{ color: {SUCCESS}; background: {SUCCESS_BG}; border-radius: 10px; padding: 3px 10px; font-size: 12px; }}
QLabel[badge="warning"] {{ color: {WARNING}; background: {WARNING_BG}; border-radius: 10px; padding: 3px 10px; font-size: 12px; }}
QLabel[badge="danger"] {{ color: {DANGER}; background: {DANGER_BG}; border-radius: 10px; padding: 3px 10px; font-size: 12px; }}
QLabel[badge="primary"] {{ color: {PRIMARY}; background: {PRIMARY_LIGHT}; border-radius: 10px; padding: 3px 10px; font-size: 12px; }}
QLabel[badge="neutral"] {{ color: {TEXT_SECONDARY}; background: {NEUTRAL_BG}; border-radius: 10px; padding: 3px 10px; font-size: 12px; }}

/* ---- 平台品牌胶囊（hnwb 蓝 / sxjob 橙） ---- */
QLabel[platformChip="hnwb"] {{
    color: #FFFFFF; background: {PRIMARY}; border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: bold;
}}
QLabel[platformChip="sxjob"] {{
    color: #FFFFFF; background: #F5871F; border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: bold;
}}

/* ---- 底部固定操作栏 ---- */
QWidget#BottomBar {{
    background: #FFFFFF; border-top: 2px solid {BORDER};
}}
QWidget#BottomBar QPushButton {{
    min-height: 42px; padding: 0 24px; font-size: 14px; font-weight: 600;
}}
QLabel#BottomBarStatus {{ color: {TEXT}; font-size: 13px; font-weight: 500; padding: 0 8px; }}

/* ---- 统计卡片图标块 ---- */
QWidget#StatIconBlue {{ background: {PRIMARY}; border-radius: 20px; }}
QWidget#StatIconGreen {{ background: {SUCCESS}; border-radius: 20px; }}
QWidget#StatIconRed {{ background: {DANGER}; border-radius: 20px; }}
QWidget#StatIconOrange {{ background: {WARNING}; border-radius: 20px; }}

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
QMenu {{ background: {WORKSPACE}; border: 1px solid {BORDER}; border-radius: 6px; }}
QMenu::item {{ padding: 8px 28px; }}
QMenu::item:selected {{ background: {PRIMARY_LIGHT}; color: {PRIMARY}; border-radius: 4px; }}

/* ---- 大号进度条（工作台执行进度卡） ---- */
QProgressBar#ProgressBigBar {{
    background: {NEUTRAL_BG}; border: 1px solid {BORDER}; border-radius: 12px;
    min-height: 28px; max-height: 32px; text-align: center; color: {TEXT}; font-size: 12px;
}}
QProgressBar#ProgressBigBar::chunk {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 {PRIMARY}, stop:1 {SUCCESS});
    border-radius: 11px;
}}

/* ---- 大号分数/百分比（工作台执行进度卡） ---- */
QLabel#BigFraction {{ font-size: 48px; font-weight: 900; color: {TEXT}; }}
QLabel#BigPercent {{ font-size: 32px; font-weight: 800; color: {PRIMARY}; }}

/* ---- 图例圆点 ---- */
QWidget#LegendDot {{ border-radius: 5px; min-width: 10px; min-height: 10px; max-width: 10px; max-height: 10px; }}

/* ---- 系统状态项 ---- */
QLabel#SystemItem {{ background: #F0F4FA; border-radius: 8px; padding: 10px; border: 1px solid rgba(0,0,0,0.04); }}

/* ---- 分页器 ---- */
QPushButton[pagerBtn="true"] {{
    background: transparent; color: {TEXT_SECONDARY}; border: 1px solid {BORDER};
    border-radius: 4px; min-height: 28px; min-width: 28px; padding: 2px 8px; font-size: 12px;
}}
QPushButton[pagerBtn="true"]:hover {{ background: {APP_BG}; }}
QPushButton[pagerBtn="true"][active="true"] {{
    background: {PRIMARY}; color: #FFFFFF; border: 1px solid {PRIMARY};
}}
"""


def apply_theme(widget) -> None:
    """对窗口一次性应用统一主题（MainWindow 调用；子页面继承，不重复设置）。"""
    widget.setStyleSheet(build_qss())
