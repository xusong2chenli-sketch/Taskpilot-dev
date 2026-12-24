"""TP-UI-001 新增：统一 UI 框架专项测试（QT_QPA_PLATFORM=offscreen）。

范围与真实性说明：
- offscreen 离屏渲染驱动真实 PySide6 控件，验证导航结构/页面切换/线程与连接不重复/
  首页真实统计/API Key 掩码与日志安全/时间筛选/群配置修改时间/窗口行为与托盘分支/
  人工核验安全拒绝的界面呈现；
- offscreen 不等同真实 Windows 桌面交互（托盘图标真实显示、DPI、鼠标点击等），
  真实桌面验收在测试报告中单独标注；托盘不可用时相关分支以桩模拟isVisible验证逻辑；
- 所有发送/同步均为模拟功能，不连接任何外部平台；QMessageBox 以桩替换防阻塞；
- 未安装 PySide6 时整文件跳过（skip），不虚报通过。
"""
import gc
import os
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication, QMessageBox, QLineEdit, QInputDialog
    from PySide6.QtCore import QCoreApplication, QThread, Qt, QDateTime
    PYSIDE_AVAILABLE = True
except ImportError:
    PYSIDE_AVAILABLE = False

if PYSIDE_AVAILABLE:
    from taskpilot.config import DATA_DIR
    from taskpilot.database import Database
    from taskpilot.models import Task
    from taskpilot.repository import TaskRepository
    from taskpilot.services.node_service import NodeService
    from taskpilot.services.sync_service import MockTaskAdapter
    from taskpilot.ui.main_window import MainWindow, STATUS_LABELS
    from taskpilot.ui.components.sidebar import NAV_ITEMS
    from taskpilot.ui.components import status_badge
    from taskpilot.ui.pages.settings_page import (UI_SETTINGS_KEY, UI_SETTINGS_DEFAULT,
                                                  load_ui_settings, save_ui_settings)

PAST = "2020-01-01T00:00:00"
FUTURE = "2099-01-01T09:00:00"
SECRET_KEY = "[REDACTED:openai_key]"
EXPECTED_KEYS = ["dashboard", "tasks", "schedule", "groups", "sync",
                 "history", "review", "node", "license", "settings"]


def pump(seconds: float = 0.05):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.005)


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：UI 框架测试跳过（未验证）")
class UiBase(unittest.TestCase):
    NODE_WXID = "wxid_ui"

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "ui.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(self.NODE_WXID)
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            self.win = MainWindow(self.repo)
            pump(0.02)
        self.win.schedule_timer.stop()
        self.win.sync_timer.stop()
        self.win.sync.adapter = MockTaskAdapter(records=[
            {"external_task_id": "UI-MOCK-001", "wxid": self.NODE_WXID, "group_name": "UI模拟群",
             "message": "UI 框架测试模拟消息", "scheduled_at": FUTURE}])

    def tearDown(self):
        self.win.schedule_timer.stop(); self.win.sync_timer.stop()
        self.win.scheduler_runner.stop(wait_ms=5000)
        self.win.sync_runner.stop(wait_ms=5000)
        self.win.deleteLater()
        pump(0.05)
        self.tmp.cleanup()

    def make_task(self, **kw) -> int:
        defaults = dict(wxid=self.NODE_WXID, group_name="群", message="内容", scheduled_at=PAST)
        defaults.update(kw)
        return self.repo.create(Task(**defaults))


class NavigationTests(UiBase):
    def test_sidebar_structure_matches_spec(self):
        """导航扁平10项菜单（0.2.0 视觉重构，无分区标题）。"""
        keys = [key for key, _, _ in NAV_ITEMS]
        self.assertEqual(keys, EXPECTED_KEYS)
        self.assertEqual(set(self.win.pages.keys()), set(EXPECTED_KEYS))
        self.assertEqual(set(self.win.sidebar.buttons.keys()), set(EXPECTED_KEYS))

    def test_default_page_is_dashboard(self):
        self.assertIs(self.win.stack.currentWidget(), self.win.pages["dashboard"])
        self.assertTrue(self.win.sidebar.buttons["dashboard"].isChecked())

    def test_all_ten_pages_switchable(self):
        for key in EXPECTED_KEYS:
            self.win.switch_page(key)
            self.assertIs(self.win.stack.currentWidget(), self.win.pages[key])
            self.assertTrue(self.win.sidebar.buttons[key].isChecked())

    def test_sidebar_click_switches_page(self):
        self.win.sidebar.buttons["review"].click()
        pump(0.02)
        self.assertIs(self.win.stack.currentWidget(), self.win.pages["review"])

    def test_status_labels_namespace_compatible(self):
        """STATUS_LABELS 唯一定义处迁移后，main_window 命名空间保持同一对象。"""
        self.assertIs(STATUS_LABELS, status_badge.STATUS_LABELS)
        self.assertEqual(STATUS_LABELS["needs_review"], "待人工核验")


class ThreadAndConnectionTests(UiBase):
    def test_page_switch_no_new_threads_or_connections(self):
        """页面切换不重复启动后台线程、不重复创建数据库连接（§7/§9）。"""
        before_threads = {id(t) for t in gc.get_objects() if isinstance(t, QThread)}
        before_dbs = {id(d) for d in gc.get_objects() if isinstance(d, Database)}
        sched_thread = self.win.scheduler_runner.thread
        sync_thread = self.win.sync_runner.thread
        for _ in range(2):
            for key in EXPECTED_KEYS:
                self.win.switch_page(key)
        after_threads = {id(t) for t in gc.get_objects() if isinstance(t, QThread)}
        after_dbs = {id(d) for d in gc.get_objects() if isinstance(d, Database)}
        self.assertEqual(before_threads, after_threads)
        self.assertEqual(before_dbs, after_dbs)
        self.assertIs(self.win.scheduler_runner.thread, sched_thread)
        self.assertIs(self.win.sync_runner.thread, sync_thread)
        self.assertTrue(sched_thread.isRunning())
        self.assertTrue(sync_thread.isRunning())

    def test_pages_share_same_repo(self):
        for page in self.win.pages.values():
            self.assertIs(page.win.repo, self.win.repo)
            self.assertIs(page.win.repo.db, self.win.repo.db)


class DashboardRealDataTests(UiBase):
    def test_cards_follow_database_stats(self):
        """首页卡片来自 SQLite 真实统计，随数据变化（§4/§9，禁止固定假数据）。"""
        today = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        t1 = self.make_task(scheduled_at=today)                       # pending 今日
        t2 = self.make_task(scheduled_at=FUTURE)
        self.repo.set_status(t2, "simulated")
        t3 = self.make_task(scheduled_at=PAST)
        self.repo.set_status(t3, "failed")
        t4 = self.make_task(scheduled_at=PAST)
        self.repo.set_status(t4, "needs_review")
        page = self.win.pages["dashboard"]
        page.refresh()
        # 【书面豁免 TP-UI-003】四卡为今日口径（§3.3/§11），待核验计数移入 extra_stats；
        # 断言仍逐卡对照 SQLite 真实统计，禁止固定假数据的原则不变。
        stats = self.repo.workbench_stats(datetime.now().strftime("%Y-%m-%d"))
        self.assertEqual(page.card_today.value_label.text(), str(stats["today_total"]))
        self.assertEqual(page.card_success.value_label.text(), str(stats["today_success"]))
        self.assertEqual(page.card_waiting.value_label.text(), str(stats["today_waiting"]))
        self.assertEqual(page.card_failed.value_label.text(), str(stats["today_failed"]))
        self.assertIn(f"待人工核验 {stats['review_total']}", page.extra_stats.text())
        self.assertEqual(stats["today_total"], 1)
        self.assertEqual(stats["today_success"], 0)
        self.assertEqual(stats["today_waiting"], 1)
        self.assertEqual(stats["review_total"], 1)
        # 数据变化后卡片随之变化
        self.make_task(scheduled_at=today)
        page.refresh()
        self.assertEqual(page.card_today.value_label.text(), "2")
        self.assertEqual(page.card_waiting.value_label.text(), "2")

    def test_recent_tasks_and_detail_signal(self):
        tid = self.make_task(group_name="最近任务群")
        page = self.win.pages["dashboard"]
        page.refresh()
        self.assertGreaterEqual(page.table.rowCount(), 1)
        index = page.table.model().index(0, 0)
        with patch("taskpilot.ui.main_window.TaskDetailDialog") as Dlg:
            page.table.doubleClicked.emit(index)
            self.assertTrue(Dlg.called)
            row_arg = Dlg.call_args[0][1]
            self.assertEqual(row_arg["id"], tid)

    def test_run_status_shows_real_node_and_mock_sync(self):
        # 【书面豁免 TP-UI-003】run_status_label 由「系统运行状态卡＋底部控制栏」承接（§11）：
        # 节点 wxid/模拟模式/平台未连接状态仍须来自真实服务口径。
        page = self.win.pages["dashboard"]
        page.refresh()
        self.assertIn(self.NODE_WXID, page.control_node_label.text())
        self.assertIn("模拟模式", page.control_node_label.text())
        sync_state = page.system_labels["sync"][1].text()
        self.assertIn("未配置", sync_state)  # 夹具未配置外部平台：如实显示，不伪造已连接
        self.assertIn("模拟", page.system_labels["sender"][1].text())
        self.assertIn("未接入", page.system_labels["license"][1].text())


class ApiKeySafetyTests(UiBase):
    def test_key_masked_and_not_in_logs(self):
        """保存后 Key 掩码展示；明文不出现在普通日志与同步日志表（§5.4/§9）。"""
        self.win.api_config.save_config("https://example.invalid/api", SECRET_KEY)
        page = self.win.pages["sync"]
        page.refresh()
        self.assertEqual(page.api_key.echoMode(), QLineEdit.Password)
        self.assertNotIn(SECRET_KEY, page.key_mask_label.text())
        self.assertIn("****", page.key_mask_label.text())
        for i in range(page.log_table.rowCount()):
            for j in range(page.log_table.columnCount()):
                item = page.log_table.item(i, j)
                if item:
                    self.assertNotIn(SECRET_KEY, item.text())
        log_path = DATA_DIR / "logs" / "taskpilot.log"
        if log_path.exists():
            self.assertNotIn(SECRET_KEY, log_path.read_text(encoding="utf-8", errors="replace"))

    def test_key_visibility_toggle(self):
        page = self.win.pages["sync"]
        self.assertEqual(page.api_key.echoMode(), QLineEdit.Password)
        page.toggle_key_visibility()
        self.assertEqual(page.api_key.echoMode(), QLineEdit.Normal)
        page.toggle_key_visibility()
        self.assertEqual(page.api_key.echoMode(), QLineEdit.Password)

    def test_no_fake_connection_success(self):
        """不存在虚假连接成功状态（§9）：测试连接永远明示未配置真实接口。"""
        self.win.api_config.save_config("https://example.invalid/api", SECRET_KEY)
        result = self.win.api_config.test_connection()
        self.assertFalse(result["ok"])
        page = self.win.pages["sync"]
        page.refresh()
        self.assertNotIn("连接成功", page.status_label.text())
        self.assertIn("真实接口未接入", page.status_label.text())
        self.assertIn("模拟", page.status_label.text())

    def test_sync_page_marks_mock(self):
        page = self.win.pages["sync"]
        page.refresh()
        self.assertIn("模拟", page.status_label.text())


class TaskPageFilterTests(UiBase):
    def test_time_range_filter(self):
        self.make_task(scheduled_at=PAST, group_name="旧任务群")
        tid_new = self.make_task(scheduled_at=FUTURE, group_name="新任务群")
        page = self.win.pages["tasks"]
        self.win.refresh()
        self.assertEqual(self.win.table.rowCount(), 2)
        fmt = "yyyy-MM-ddTHH:mm:ss"
        page.time_from.setDateTime(QDateTime.fromString("2099-01-01T00:00:00", fmt))
        page.time_to.setDateTime(QDateTime.fromString("2099-12-31T23:59:59", fmt))
        page.time_enabled.setChecked(True)
        self.assertEqual(self.win.table.rowCount(), 1)
        self.assertEqual(self.win.table.item(0, 0).text(), str(tid_new))
        page.time_enabled.setChecked(False)
        self.assertEqual(self.win.table.rowCount(), 2)

    def test_empty_state_toggle(self):
        page = self.win.pages["tasks"]
        self.win.external_search.setText("不存在的编号XYZ")
        self.assertTrue(self.win.table.isHidden())
        self.assertFalse(page.empty.isHidden())
        self.win.external_search.setText("")
        self.make_task()
        self.win.refresh()
        self.assertFalse(self.win.table.isHidden())
        self.assertTrue(page.empty.isHidden())


class GroupConfigTests(UiBase):
    def test_updated_at_recorded_and_shown(self):
        page = self.win.pages["groups"]
        page.group_name.setText("外部平台群A")
        with patch.object(QMessageBox, "information"):
            page.save()
        config = self.win.task_group.get_config()
        self.assertTrue(config.get("updated_at"))
        self.assertIn("修改时间", page.meta_label.text())
        self.assertIn(config["updated_at"], page.meta_label.text())

    def test_unmapped_not_equated(self):
        page = self.win.pages["groups"]
        page.group_name.setText("外部平台群B")
        page.enabled.setChecked(True)  # 显式启用，排除「配置停用」分支干扰
        with patch.object(QMessageBox, "information"):
            page.save()
        self.assertIn("映射规则缺失", page.resolve_label.text())
        mapped, status = self.win.task_group.resolve_group("外部平台群B")
        self.assertEqual(status, "unmapped")
        self.assertIsNone(mapped)


class HistoryAndScheduleTests(UiBase):
    def test_history_search_and_result_filter(self):
        t_ok = self.make_task(group_name="成功群")
        t_bad = self.make_task(group_name="失败群")
        self.repo.add_send_log(t_ok, True, "模拟发送成功")
        self.repo.add_send_log(t_bad, False, "模拟失败：示例错误")
        page = self.win.pages["history"]
        page.refresh()
        self.assertEqual(page.table.rowCount(), 2)
        page.result_filter.setCurrentIndex(page.result_filter.findData(True))
        self.assertEqual(page.table.rowCount(), 1)
        self.assertIn("成功（模拟）", page.table.item(0, 5).text())
        page.result_filter.setCurrentIndex(page.result_filter.findData(None))
        page.search.setText("失败群")
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 2).text(), "失败群")

    def test_schedule_page_readonly_plan(self):
        self.make_task(scheduled_at=FUTURE)                 # pending 入计划
        t_done = self.make_task(scheduled_at=PAST)
        self.repo.set_status(t_done, "simulated")           # 终态不入计划
        page = self.win.pages["schedule"]
        page.refresh()
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 0).text(), "1")  # 执行顺序
        self.assertEqual(page.table.item(0, 5).text(), "待发送")


class ReviewSafetyUiTests(UiBase):
    def test_review_page_lists_pending(self):
        tid = self.make_task()
        self.repo.set_status(tid, "needs_review")
        page = self.win.pages["review"]
        page.refresh()
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 0).text(), str(tid))
        self.assertEqual(page.table.item(0, 7).text(), "待人工核验")

    def test_confirm_not_sent_surfaces_safety_rejection(self):
        """执行者存活守卫拒绝时，界面明确提示且不改变任务状态（不绕过发送保护）。"""
        tid = self.make_task()
        self.repo.set_status(tid, "needs_review")
        page = self.win.pages["review"]
        page.refresh()
        page.table.selectRow(0)
        with patch.object(page.review, "confirm_not_sent",
                          side_effect=RuntimeError("执行者仍存活，禁止核验放行")), \
             patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
             patch.object(QInputDialog, "getText", return_value=("已核实", True)), \
             patch.object(QMessageBox, "warning") as warn, \
             patch.object(QMessageBox, "information"):
            page.confirm_not_sent()
            self.assertTrue(warn.called)
            self.assertIn("安全拒绝", warn.call_args[0][1])
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")


class WindowBehaviorTests(UiBase):
    def test_default_size_and_title(self):
        self.assertEqual(self.win.size().width(), 1440)
        self.assertEqual(self.win.size().height(), 960)
        self.assertIn("TaskPilot", self.win.windowTitle())
        self.assertIn("0.2.1", self.win.windowTitle())

    def test_maximize_and_restore(self):
        self.win.show()
        pump(0.02)
        self.win.setWindowState(self.win.windowState() | Qt.WindowMaximized)
        pump(0.02)
        self.assertTrue(self.win.isMaximized())
        self.win.showNormal()
        pump(0.02)
        self.assertFalse(self.win.isMaximized())
        self.win.close()

    def test_default_close_action_is_exit(self):
        self.assertEqual(UI_SETTINGS_DEFAULT["close_action"], "exit")
        self.assertEqual(self.win._ui_settings["close_action"], "exit")
        self.assertTrue(self.win.close())  # 默认直接走既有安全关闭流程

    def test_close_action_tray_hides_and_keeps_threads(self):
        self.win._ui_settings = dict(self.win._ui_settings, close_action="tray")
        self.win.show()
        pump(0.02)
        with patch.object(self.win.tray, "isVisible", return_value=True), \
             patch.object(self.win.tray, "showMessage"):
            self.assertFalse(self.win.close())       # event.ignore()
            self.assertFalse(self.win.isVisible())   # 隐藏到托盘
            self.assertTrue(self.win.scheduler_runner.thread.isRunning())
            self.assertTrue(self.win.sync_runner.thread.isRunning())
        self.win._ui_settings["close_action"] = "exit"
        self.assertTrue(self.win.close())            # 显式退出仍走安全收尾

    def test_close_action_ask_cancel_keeps_window(self):
        self.win._ui_settings = dict(self.win._ui_settings, close_action="ask")
        self.win.show()
        pump(0.02)
        with patch.object(self.win.tray, "isVisible", return_value=True), \
             patch.object(QMessageBox, "exec", return_value=0), \
             patch.object(QMessageBox, "clickedButton", return_value=None):
            self.assertFalse(self.win.close())       # 取消 → 窗口保持
            self.assertTrue(self.win.isVisible())
        self.win._ui_settings["close_action"] = "exit"
        self.assertTrue(self.win.close())

    def test_minimize_button_fallback_when_tray_unavailable(self):
        self.win.show()
        pump(0.02)
        with patch.object(self.win.tray, "isVisible", return_value=False):
            self.win.minimize_to_tray()
            self.assertTrue(self.win.isMinimized())
        self.win.showNormal()
        self.win.close()

    def test_ui_settings_persist_and_reload(self):
        page = self.win.pages["settings"]
        idx = page.close_combo.findData("tray")
        page.close_combo.setCurrentIndex(idx)
        page.tray_check.setChecked(False)
        with patch.object(QMessageBox, "information"):
            page.save_window_settings()
        self.assertEqual(self.win._ui_settings["close_action"], "tray")
        self.assertFalse(self.win._ui_settings["minimize_to_tray"])
        raw = self.repo.get_setting(UI_SETTINGS_KEY)
        self.assertIn("tray", raw)
        # 重启保留：同一数据库新建窗口读取持久化设置
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            win2 = MainWindow(self.repo)
            pump(0.02)
        try:
            self.assertEqual(win2._ui_settings["close_action"], "tray")
            self.assertFalse(win2._ui_settings["minimize_to_tray"])
        finally:
            win2.schedule_timer.stop(); win2.sync_timer.stop()
            win2.scheduler_runner.stop(wait_ms=5000)
            win2.sync_runner.stop(wait_ms=5000)
            win2.deleteLater()
            pump(0.05)

    def test_license_page_marks_dev_state(self):
        # TP-LIC-001：无校验密钥时授权页必须如实显示占位模式，绝不谎报已授权
        import unittest.mock as _mock, os
        page = self.win.pages["license"]
        with _mock.patch.dict(os.environ, {}, clear=True):
            os.environ.pop("TASKPILOT_LICENSE_SECRET", None)
            os.environ.pop("TASKPILOT_LICENSE_SECRET_FILE", None)
            page.refresh()
        text = page.status_label.text()
        self.assertIn("占位模式", text)
        self.assertNotIn("已授权", text)
        self.assertFalse(page.activate_btn.isEnabled())


if __name__ == "__main__":
    unittest.main()