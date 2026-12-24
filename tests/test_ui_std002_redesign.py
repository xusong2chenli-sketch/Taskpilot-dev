"""TP-UI-STD-002 视觉重构专项测试（0.2.0）。

验证范围：
1. 主题色板（theme.py）- 深蓝色侧边栏、浅蓝色工作区、卡片蓝标题栏
2. 组件视觉（sidebar、topbar、status_card、status_badge、page_header）
3. 页面布局（dashboard 2×3 系统状态网格、统计卡图标块）
4. 所有页面使用 PageHeader + _card_frame 蓝标题栏
5. 窗口尺寸与边距规范

不验证运行时数据，仅验证视觉结构与样式。
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication, QLabel, QFrame, QMessageBox
    PYSIDE_AVAILABLE = True
except ImportError:
    PYSIDE_AVAILABLE = False


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：跳过视觉测试")
class TestThemeColors(unittest.TestCase):
    """测试主题色板完整性（TP-UI-STD-002 §3）。"""

    def test_theme_has_blue_sidebar_colors(self):
        """主题必须包含深蓝色侧边栏色值。"""
        from taskpilot.ui.styles.theme import THEME
        self.assertIn("SIDEBAR_BG_TOP", THEME)
        self.assertIn("SIDEBAR_BG_BOTTOM", THEME)
        # 深蓝色系：#1A4494 或类似深蓝
        sidebar_top = THEME["SIDEBAR_BG_TOP"]
        self.assertTrue(
            sidebar_top.startswith("#1") or sidebar_top.startswith("#0"),
            f"SIDEBAR_BG_TOP 应为深蓝色，当前为 {sidebar_top}"
        )

    def test_theme_has_light_blue_workspace_colors(self):
        """主题必须包含浅蓝色工作区色值。"""
        from taskpilot.ui.styles.theme import THEME
        self.assertIn("CARD_BG", THEME)
        self.assertIn("PAGE_BG", THEME)
        # 浅蓝色系：#F7FBFF 或类似浅蓝
        card_bg = THEME["CARD_BG"]
        self.assertTrue(
            card_bg.startswith("#F") or card_bg.startswith("#E"),
            f"CARD_BG 应为浅蓝色，当前为 {card_bg}"
        )

    def test_theme_has_card_header_blue(self):
        """主题必须包含卡片蓝标题栏色值。"""
        from taskpilot.ui.styles.theme import THEME
        self.assertIn("CARD_HEADER_BLUE", THEME)
        # 蓝色标题栏：#2F52B6 或类似蓝色
        header_blue = THEME["CARD_HEADER_BLUE"]
        self.assertTrue(
            header_blue.startswith("#2") or header_blue.startswith("#3"),
            f"CARD_HEADER_BLUE 应为蓝色，当前为 {header_blue}"
        )

    def test_theme_has_status_colors(self):
        """主题必须包含状态色（成功绿、警告橙、危险红）。"""
        from taskpilot.ui.styles.theme import THEME
        self.assertIn("SUCCESS", THEME)
        self.assertIn("WARNING", THEME)
        self.assertIn("DANGER", THEME)

    def test_theme_has_text_colors(self):
        """主题必须包含文本色值。"""
        from taskpilot.ui.styles.theme import THEME
        self.assertIn("TEXT", THEME)
        self.assertIn("TEXT_SECONDARY", THEME)
        self.assertIn("TEXT_DISABLED", THEME)


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：跳过视觉测试")
class TestComponentVisualSpec(unittest.TestCase):
    """测试组件视觉规范（TP-UI-STD-002 §4）。"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_sidebar_has_license_card(self):
        """Sidebar 必须有授权卡区域。"""
        from taskpilot.ui.components.sidebar import Sidebar
        sidebar = Sidebar()
        self.assertTrue(hasattr(sidebar, "_license_widget"), "Sidebar 缺少 _license_widget")

    def test_sidebar_width_210(self):
        """Sidebar 宽度应为 210px。"""
        from taskpilot.ui.components.sidebar import Sidebar
        sidebar = Sidebar()
        self.assertEqual(sidebar.width(), 210, "Sidebar 宽度应为 210px")

    def test_topbar_has_mode_chip(self):
        """TopBar 必须有模式标签（模拟运行）。"""
        from taskpilot.ui.components.topbar import TopBar
        topbar = TopBar()
        self.assertTrue(hasattr(topbar, "mode_chip"), "TopBar 缺少 mode_chip")

    def test_topbar_height_56(self):
        """TopBar 高度应为 56px。"""
        from taskpilot.ui.components.topbar import TopBar
        topbar = TopBar()
        self.assertEqual(topbar.height(), 56, "TopBar 高度应为 56px")

    def test_status_card_supports_icon_text(self):
        """StatusCard 必须支持图标文本参数。"""
        from taskpilot.ui.components.status_card import StatusCard
        card = StatusCard("测试", "100", icon_text="📋", icon_kind="primary")
        self.assertTrue(hasattr(card, "_icon_label"), "StatusCard 缺少 _icon_label")

    def test_status_card_supports_icon_kind(self):
        """StatusCard 必须支持图标类型参数（primary/success/danger/warning）。"""
        from taskpilot.ui.components.status_card import StatusCard
        for kind in ["primary", "success", "danger", "warning"]:
            card = StatusCard("测试", "100", icon_text="●", icon_kind=kind)
            self.assertIsNotNone(card, f"StatusCard 无法创建 icon_kind={kind}")

    def test_page_header_has_title_and_subtitle(self):
        """PageHeader 必须有标题和副标题标签。"""
        from taskpilot.ui.components.page_header import PageHeader
        header = PageHeader("工作台", "任务调度与执行监控")
        self.assertTrue(hasattr(header, "title_label"), "PageHeader 缺少 title_label")
        self.assertTrue(hasattr(header, "subtitle_label"), "PageHeader 缺少 subtitle_label")
        self.assertEqual(header.title_label.text(), "工作台")
        self.assertEqual(header.subtitle_label.text(), "任务调度与执行监控")


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：跳过视觉测试")
class TestPageLayoutSpec(unittest.TestCase):
    """测试页面布局规范（TP-UI-STD-002 §5）。"""

    @classmethod
    def setUpClass(cls):
        from types import SimpleNamespace
        cls.app = QApplication.instance() or QApplication([])
        cls.mock_win = SimpleNamespace(
            workbench=SimpleNamespace(get_stats=lambda: {"today_total": 0, "today_success": 0,
                                                          "today_failed": 0, "today_waiting": 0,
                                                          "all_total": 0, "running_total": 0,
                                                          "review_total": 0},
                                      list_tasks=lambda **kw: [],
                                      get_events=lambda **kw: [],
                                      get_system_states=lambda: {}),
            node_service=SimpleNamespace(get_node=lambda: {}),
            repo=SimpleNamespace(get=lambda tid: None),
            service=SimpleNamespace(),
            refresh=lambda: None,
            manual_sync=lambda: None,
            statusBar=lambda: SimpleNamespace(showMessage=lambda *a: None),
        )

    def test_dashboard_has_system_grid_2x3(self):
        """dashboard_page 必须有 2×3 系统状态网格。"""
        from taskpilot.ui.pages.dashboard_page import DashboardPage
        page = DashboardPage(self.mock_win)
        self.assertTrue(hasattr(page, "_system_grid"), "DashboardPage 缺少 _system_grid")
        grid = page._system_grid
        self.assertIsNotNone(grid, "_system_grid 不应为 None")

    def test_dashboard_has_four_stat_cards_with_icons(self):
        """dashboard_page 必须有四张带图标块的统计卡。"""
        from taskpilot.ui.pages.dashboard_page import DashboardPage
        page = DashboardPage(self.mock_win)
        self.assertTrue(hasattr(page, "_stat_cards"), "DashboardPage 缺少 _stat_cards")
        self.assertEqual(len(page._stat_cards), 4, "DashboardPage 应有 4 张统计卡")
        for card in page._stat_cards:
            self.assertTrue(hasattr(card, "_icon_label"), "统计卡缺少 _icon_label")

    def test_dashboard_narrow_threshold_1100(self):
        """dashboard_page 窄窗阈值应为 1100px。"""
        from taskpilot.ui.pages.dashboard_page import DashboardPage
        page = DashboardPage(self.mock_win)
        self.assertEqual(page._narrow_threshold, 1100, "窄窗阈值应为 1100px")


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：跳过视觉测试")
class TestAllPagesUsePageHeader(unittest.TestCase):
    """测试所有页面使用 PageHeader 组件。"""

    def test_all_pages_import_page_header(self):
        """所有页面文件必须导入 PageHeader。"""
        pages_dir = Path(__file__).parent.parent / "taskpilot" / "ui" / "pages"
        page_files = [
            "dashboard_page.py", "task_page.py", "group_page.py",
            "sync_page.py", "history_page.py", "review_page.py",
            "node_page.py", "license_page.py", "settings_page.py",
            "schedule_page.py",
        ]
        for page_file in page_files:
            page_path = pages_dir / page_file
            if page_path.exists():
                content = page_path.read_text(encoding="utf-8")
                self.assertIn(
                    "from ..components.page_header import PageHeader",
                    content,
                    f"{page_file} 未导入 PageHeader"
                )

    def test_all_pages_use_card_frame(self):
        """所有页面文件必须使用 _card_frame 创建蓝色标题栏卡片。"""
        pages_dir = Path(__file__).parent.parent / "taskpilot" / "ui" / "pages"
        page_files = [
            "dashboard_page.py", "task_page.py", "group_page.py",
            "sync_page.py", "history_page.py", "review_page.py",
            "node_page.py", "license_page.py", "settings_page.py",
            "schedule_page.py",
        ]
        for page_file in page_files:
            page_path = pages_dir / page_file
            if page_path.exists():
                content = page_path.read_text(encoding="utf-8")
                # 检查是否使用 _card_frame 或 self._card_frame
                uses_card_frame = (
                    "_card_frame(" in content or
                    "self._card_frame(" in content
                )
                self.assertTrue(
                    uses_card_frame,
                    f"{page_file} 未使用 _card_frame 创建卡片"
                )


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：跳过视觉测试")
class TestMainWindowVisualSpec(unittest.TestCase):
    """测试主窗口视觉规范（TP-UI-STD-002 §6）。"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from taskpilot.database import Database
        from taskpilot.repository import TaskRepository
        from taskpilot.services.node_service import NodeService
        from taskpilot.ui.main_window import MainWindow
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Database(Path(cls.tmp.name) / "redesign_test.db")
        cls.repo = TaskRepository(cls.db)
        NodeService(cls.db).configure("wxid_redesign_test")
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            cls.win = MainWindow(cls.repo)
        cls.win.schedule_timer.stop()
        cls.win.sync_timer.stop()

    @classmethod
    def tearDownClass(cls):
        cls.win.deleteLater()
        cls.tmp.cleanup()

    def test_main_window_size_1440x960(self):
        """MainWindow 初始尺寸应为 1440×960。"""
        self.assertEqual(self.win.width(), 1440, "MainWindow 宽度应为 1440px")
        self.assertEqual(self.win.height(), 960, "MainWindow 高度应为 960px")

    def test_main_window_has_bottom_bar(self):
        """MainWindow 必须有底部操作栏。"""
        self.assertTrue(hasattr(self.win, "_bottom_bar"), "MainWindow 缺少 _bottom_bar")
        self.assertTrue(hasattr(self.win, "_bb_pause"), "MainWindow 缺少 _bb_pause 按钮")
        self.assertTrue(hasattr(self.win, "_bb_resume"), "MainWindow 缺少 _bb_resume 按钮")
        self.assertTrue(hasattr(self.win, "_bb_stop"), "MainWindow 缺少 _bb_stop 按钮")
        self.assertTrue(hasattr(self.win, "_bb_sync"), "MainWindow 缺少 _bb_sync 按钮")

    def test_main_window_has_sidebar(self):
        """MainWindow 必须有侧边栏。"""
        self.assertTrue(hasattr(self.win, "sidebar"), "MainWindow 缺少 sidebar")

    def test_main_window_has_topbar(self):
        """MainWindow 必须有顶栏。"""
        self.assertTrue(hasattr(self.win, "topbar"), "MainWindow 缺少 topbar")


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：跳过视觉测试")
class TestVersionNumber(unittest.TestCase):
    """测试版本号正确（TP-UI-STD-002 §7）。"""

    def test_app_version_is_0_2_0(self):
        """APP_VERSION 应为 0.2.1（候选版，含后续阶段）。"""
        from taskpilot.config import APP_VERSION
        self.assertEqual(APP_VERSION, "0.2.1", "版本号应为 0.2.1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
