"""0.1.3 新增：图形界面自动化测试（QT_QPA_PLATFORM=offscreen）。

范围与真实性说明：
- 本文件在 offscreen（离屏渲染）环境驱动真实 PySide6 控件对象，验证表格单元格内容、
  对话框逻辑、筛选、设置保存、手动同步回调与 closeEvent 线程退出保护；
- offscreen 不等同真实 Windows 桌面交互（鼠标点击、窗口渲染、DPI 等），
  真实桌面验收在测试报告中单独标注"未验证"；
- 所有发送/同步均为模拟功能，测试不连接任何外部平台；
- QMessageBox 全部以桩替换，防止模态对话框阻塞自动化测试；
- 未安装 PySide6 时整文件跳过（skip），不虚报通过。
"""
import os
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QCoreApplication
    PYSIDE_AVAILABLE = True
except ImportError:
    PYSIDE_AVAILABLE = False

if PYSIDE_AVAILABLE:
    from taskpilot.database import Database
    from taskpilot.models import Task
    from taskpilot.repository import TaskRepository
    from taskpilot.services.account_service import AccountService, AccountRepository
    from taskpilot.services.node_service import NodeService
    from taskpilot.services.scheduler import SCHEDULED_AT_FORMAT
    from taskpilot.services.sync_service import MockTaskAdapter
    from taskpilot.ui.main_window import MainWindow, NodeConfigDialog

NOW = datetime(2026, 12, 21, 10, 0, 0)
PAST = "2020-01-01T00:00:00"


def pump(seconds: float = 0.05):
    """处理 Qt 事件队列（含跨线程队列信号投递）。"""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.005)


def wait_until(predicate, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：GUI 测试跳过（未验证）")
class GuiBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    # 0.1.4 数据适配：统一配置节点 wxid_gui，夹具任务默认与节点匹配（断言不变）
    NODE_WXID = "wxid_gui"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "gui.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(self.NODE_WXID)
        # 启动节点检查提示以桩替换，并在桩保护下消化延时事件（防真实模态框阻塞）
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            self.win = MainWindow(self.repo)
            pump(0.02)
        # 关闭流程测试外不希望定时器随机触发：停掉但不影响手动 emit
        self.win.schedule_timer.stop()
        self.win.sync_timer.stop()
        # 模拟同步数据源与节点匹配（Mock 记录 wxid 适配，仍为模拟同步）
        self.win.sync.adapter = MockTaskAdapter(records=[
            {"external_task_id": "MOCK-001", "wxid": self.NODE_WXID, "group_name": "模拟测试群",
             "message": "这是一条模拟同步的示例消息", "scheduled_at": "2099-01-01T09:00:00"}])

    def tearDown(self):
        # 兜底收尾：确保线程结束，避免销毁运行中的 QThread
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


class NodeConfigDialogTests(GuiBase):
    """0.1.4 改写（原 AccountTableTests）：多账号管理界面已按单机单节点规则改为
    单节点配置界面。保留六列档案显示与启用/停用两态验证；新增配置/修改二次确认/
    待确认选定/节点不可停用断言。原"添加第二个账号/任意启停"断言与新规则根本
    冲突，按批准计划改写并在交付文档记录豁免理由。"""

    def _dialog_with_archive(self):
        # 节点 wx_alpha（setUp 已配置 wxid_gui；change_node 后旧节点档案停用保留，
        # 0.1.4 规则：历史档案不删除，共 3 行）
        self.node.change_node("wx_alpha", display_name="阿尔法", note="备注A")
        accounts = AccountService(AccountRepository(self.db))
        b = accounts.add("wx_beta", display_name="贝塔", note="备注B", instance_tag="实例2")
        self.node.set_account_enabled(b, False)  # 非节点档案可停用
        a = accounts.repo.find_by_wxid("wx_alpha")["id"]
        old = accounts.repo.find_by_wxid(self.NODE_WXID)  # 旧节点档案（停用保留）
        dlg = NodeConfigDialog(self.win, self.node)
        return dlg, accounts, a, b, old

    def test_six_columns_two_states(self):
        dlg, accounts, a, b, old = self._dialog_with_archive()
        try:
            self.assertEqual(dlg.table.rowCount(), 3)  # 0.1.4：旧节点档案保留不删除
            expected = {
                a: [str(a), "wx_alpha", "阿尔法", "启用", "备注A", ""],
                b: [str(b), "wx_beta", "贝塔", "停用", "备注B", "实例2"],
                old["id"]: [str(old["id"]), self.NODE_WXID, old["display_name"] or "",
                            "停用", old["note"] or "", old["instance_tag"] or ""],
            }
            for i in range(dlg.table.rowCount()):
                aid = int(dlg.table.item(i, 0).text())
                texts = [dlg.table.item(i, j).text() for j in range(6)]
                self.assertEqual(texts, expected[aid])
            # 非节点档案启用后刷新：该档案状态列变为启用（两态验证），旧节点档案仍停用
            self.node.set_account_enabled(b, True)
            dlg.refresh()
            for i in range(dlg.table.rowCount()):
                aid = int(dlg.table.item(i, 0).text())
                self.assertEqual(dlg.table.item(i, 3).text(),
                                 "停用" if aid == old["id"] else "启用")
                expected_wxid = {a: "wx_alpha", b: "wx_beta", old["id"]: self.NODE_WXID}[aid]
                self.assertEqual(dlg.table.item(i, 1).text(), expected_wxid)
        finally:
            dlg.deleteLater(); pump(0.02)

    def test_change_node_requires_confirm_and_sweeps(self):
        """修改节点走二次确认；确认后不匹配未完成任务停止执行（历史保留）。"""
        dlg = NodeConfigDialog(self.win, self.node)
        tid_match = self.make_task(wxid="wx_new")
        tid_old = self.make_task()  # wxid_gui
        try:
            with patch("taskpilot.ui.main_window.NodeEditDialog") as EditCls, \
                 patch.object(QMessageBox, "question", return_value=QMessageBox.No) as q, \
                 patch.object(QMessageBox, "information"):
                inst = EditCls.return_value
                inst.exec.return_value = 1
                inst.values.return_value = dict(wxid="wx_new", display_name="新节点", note="n")
                dlg.change_node()
                self.assertTrue(q.called)  # 二次确认弹出
            self.assertEqual(self.node.get_node()["wxid"], self.NODE_WXID)  # 取消不生效
            with patch("taskpilot.ui.main_window.NodeEditDialog") as EditCls, \
                 patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
                 patch.object(QMessageBox, "information"), \
                 patch.object(QMessageBox, "warning") as warn:
                inst = EditCls.return_value
                inst.exec.return_value = 1
                inst.values.return_value = dict(wxid="wx_new", display_name="新节点", note="n")
                dlg.change_node()
                self.assertFalse(warn.called,
                                 f"修改节点不应失败：{warn.call_args if warn.called else ''}")
            self.assertEqual(self.node.get_node()["wxid"], "wx_new")
            self.assertEqual(self.repo.get(tid_old)["status"], "failed")
            self.assertEqual(self.repo.get(tid_match)["status"], "pending")
            self.assertEqual(len(self.repo.list_all()), 2)  # 不删除
        finally:
            dlg.deleteLater(); pump(0.02)

    def test_node_cannot_be_disabled_via_dialog(self):
        """当前节点不可停用：对话框启停操作被服务层拒绝并提示。"""
        dlg = NodeConfigDialog(self.win, self.node)
        try:
            for i in range(dlg.table.rowCount()):
                if dlg.table.item(i, 1).text() == self.NODE_WXID:
                    dlg.table.selectRow(i); break
            with patch.object(QMessageBox, "warning") as warn:
                dlg.toggle_enabled()
                self.assertTrue(warn.called)
                self.assertIn("不能停用当前节点", warn.call_args[0][2])
            acc = self.node.accounts.repo.find_by_wxid(self.NODE_WXID)
            self.assertEqual(acc["enabled"], 1)
        finally:
            dlg.deleteLater(); pump(0.02)

    def test_pending_confirm_selection_via_dialog(self):
        """待确认状态：列表选定历史账号并二次确认后恢复 configured。"""
        self.repo.set_setting("node_config",
                              '{"wxid": "", "state": "pending_confirm", "configured_at": null}')
        accounts = AccountService(AccountRepository(self.db))
        accounts.add("wx_hist_a"); b = accounts.add("wx_hist_b")
        dlg = NodeConfigDialog(self.win, self.node)
        try:
            self.assertTrue(dlg.pending_table.isVisible() or dlg.pending_table.rowCount() == 3)
            for i in range(dlg.pending_table.rowCount()):
                if dlg.pending_table.item(i, 1).text() == "wx_hist_b":
                    dlg.pending_table.selectRow(i); break
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
                 patch.object(QMessageBox, "information"):
                dlg.confirm_pending()
            node = self.node.get_node()
            self.assertEqual(node["state"], "configured")
            self.assertEqual(node["wxid"], "wx_hist_b")
            self.assertEqual(len(accounts.list_all()), 3)  # 一条不删
            self.assertEqual(accounts.repo.get(b)["enabled"], 1)
        finally:
            dlg.deleteLater(); pump(0.02)

    def test_unconfigured_shows_prompt_and_configure_entry(self):
        """未配置：明显提示 + 首次配置入口生效（持久化）。"""
        self.repo.set_setting("node_config",
                              '{"wxid": "", "state": "unconfigured", "configured_at": null}')
        dlg = NodeConfigDialog(self.win, self.node)
        try:
            self.assertIn("未配置", dlg.info.text())
            with patch("taskpilot.ui.main_window.NodeEditDialog") as EditCls, \
                 patch.object(QMessageBox, "information"):
                inst = EditCls.return_value
                inst.exec.return_value = 1
                inst.values.return_value = dict(wxid="wx_first", display_name="首节点", note="")
                dlg.configure_node()
            node = NodeService(Database(self.db.path)).get_node()
            self.assertEqual(node["wxid"], "wx_first")  # 重开数据库仍有效（持久化）
            self.assertEqual(node["state"], "configured")
        finally:
            dlg.deleteLater(); pump(0.02)


class MainWindowTests(GuiBase):
    def test_window_starts_and_shows_task(self):
        tid = self.make_task(wxid="wx_a", group_name="研发群")
        self.win.refresh()
        self.assertEqual(self.win.table.rowCount(), 1)
        self.assertEqual(self.win.table.item(0, 0).text(), str(tid))
        self.assertEqual(self.win.table.item(0, 1).text(), "wx_a")
        self.assertEqual(self.win.table.item(0, 2).text(), "研发群")
        self.assertEqual(self.win.table.item(0, 5).text(), "待发送")
        self.assertIn("TaskPilot", self.win.windowTitle())

    def test_add_task_via_dialog(self):
        with patch("taskpilot.ui.main_window.TaskDialog") as DlgCls:
            inst = DlgCls.return_value
            inst.exec.return_value = 1
            inst.task.return_value = Task(wxid=self.NODE_WXID, group_name="新群",
                                          message="新消息", scheduled_at=PAST)
            self.win.add_task()
        rows = self.repo.list_all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["group_name"], "新群")

    def test_edit_task_normal(self):
        tid = self.make_task()
        self.win.refresh(); self.win.table.selectRow(0)
        with patch("taskpilot.ui.main_window.TaskDialog") as DlgCls:
            inst = DlgCls.return_value
            inst.exec.return_value = 1
            inst.task.return_value = Task(wxid=self.NODE_WXID, group_name="改后群",
                                          message="改后内容", scheduled_at=PAST)
            self.win.edit_task()
        self.assertEqual(self.repo.get(tid)["group_name"], "改后群")

    def test_edit_sending_blocked_with_prompt(self):
        tid = self.make_task()
        self.assertIsNotNone(self.repo.claim_task(tid, NOW.strftime(SCHEDULED_AT_FORMAT)))
        self.win.refresh(); self.win.table.selectRow(0)
        with patch.object(QMessageBox, "information") as info, \
             patch("taskpilot.ui.main_window.TaskDialog") as DlgCls:
            self.win.edit_task()
            self.assertTrue(info.called)
            self.assertIn("正在执行", info.call_args[0][2])
            DlgCls.assert_not_called()  # 对话框根本未打开
        self.assertEqual(self.repo.get(tid)["group_name"], "群")

    def test_edit_race_latest_status_backfill(self):
        """对话框打开期间任务被后台完成：保存时用最新状态回填，不覆盖为旧状态。"""
        tid = self.make_task()
        self.win.refresh(); self.win.table.selectRow(0)

        def exec_and_finalize():
            # 模拟对话框停留期间调度器完成任务
            self.repo.set_status(tid, "simulated")
            return 1

        with patch("taskpilot.ui.main_window.TaskDialog") as DlgCls:
            inst = DlgCls.return_value
            inst.exec.side_effect = exec_and_finalize
            inst.task.return_value = Task(wxid=self.NODE_WXID, group_name="改群", message="内容",
                                          scheduled_at=PAST, status="pending")
            self.win.edit_task()
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "simulated")  # 未被旧 pending 覆盖
        self.assertEqual(row["group_name"], "改群")

    def test_delete_sending_blocked_with_prompt(self):
        tid = self.make_task()
        self.assertIsNotNone(self.repo.claim_task(tid, NOW.strftime(SCHEDULED_AT_FORMAT)))
        self.win.refresh(); self.win.table.selectRow(0)
        with patch.object(QMessageBox, "information") as info, \
             patch.object(QMessageBox, "question") as question:
            self.win.delete_task()
            self.assertTrue(info.called)
            question.assert_not_called()  # 未进入删除确认
        self.assertIsNotNone(self.repo.get(tid))

    def test_delete_normal_with_confirm(self):
        tid = self.make_task()
        self.win.refresh(); self.win.table.selectRow(0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.win.delete_task()
        self.assertIsNone(self.repo.get(tid))

    def test_search_and_status_filter(self):
        a = self.make_task(wxid="wx_a", group_name="研发一群")
        b = self.make_task(wxid="wx_b", group_name="市场二群")
        self.repo.set_status(b, "failed")
        self.win.status_filter.setCurrentIndex(
            self.win.status_filter.findData("failed"))
        pump(0.02)
        self.assertEqual(self.win.table.rowCount(), 1)
        self.assertEqual(self.win.table.item(0, 0).text(), str(b))
        self.win.status_filter.setCurrentIndex(self.win.status_filter.findData(""))
        self.win.group_search.setText("研发")
        pump(0.02)
        self.assertEqual(self.win.table.rowCount(), 1)
        self.assertEqual(self.win.table.item(0, 0).text(), str(a))
        self.win.group_search.setText("")
        self.win.wxid_search.setText("wx_b")
        pump(0.02)
        self.assertEqual(self.win.table.item(0, 0).text(), str(b))

    def test_settings_save_updates_interval(self):
        with patch("taskpilot.ui.main_window.SettingsDialog") as DlgCls:
            inst = DlgCls.return_value
            inst.exec.return_value = 1
            inst.apply.side_effect = lambda: (self.win.settings.set_sync_interval(45),
                                              self.win.settings.set_max_retries(2))[0]
            self.win.open_settings()
        self.assertEqual(self.win.settings.get_sync_interval(), 45)
        self.assertEqual(self.win.sync_timer.interval(), 45000)
        self.assertEqual(self.win.settings.get_max_retries(), 2)

    def test_manual_sync_shows_result(self):
        with patch.object(QMessageBox, "information") as info:
            self.win.manual_sync()
            self.assertTrue(wait_until(lambda: info.called, timeout=10))
        self.assertIn("模拟同步", info.call_args[0][1])
        rows = self.repo.list_all()
        self.assertEqual(len(rows), 1)  # Mock 适配器一条示例任务
        self.assertEqual(rows[0]["source"], "api")

    def test_background_schedule_ui_responsive(self):
        """后台调度执行时 GUI 事件循环仍可处理事件（不冻结）。"""
        self.make_task()
        ticks = []
        from PySide6.QtCore import QTimer
        probe = QTimer(); probe.setInterval(10)
        probe.timeout.connect(lambda: ticks.append(1)); probe.start()
        self.win.trigger_schedule.emit()
        self.assertTrue(wait_until(
            lambda: self.repo.list_all()[0]["status"] == "simulated", timeout=10))
        probe.stop()
        self.assertGreater(len(ticks), 0)  # 调度期间 GUI 定时器仍在触发


class ShutdownTests(GuiBase):
    """P0：正常退出与超时退出。不使用 terminate；超时时窗口保持存活。"""

    def test_normal_close_threads_finished(self):
        self.win.show()
        pump(0.05)
        self.assertTrue(self.win.close())
        pump(0.05)
        self.assertTrue(self.win.scheduler_runner.thread.isFinished())
        self.assertTrue(self.win.sync_runner.thread.isFinished())
        self.assertFalse(self.win.isVisible())

    def test_stopping_flag_blocks_new_runs(self):
        """停止标志置位后，排队的触发不再启动新任务。"""
        self.win.scheduler_worker.request_stop()
        self.win.sync_worker.request_stop()
        self.make_task()
        self.win.trigger_schedule.emit()
        self.win.trigger_sync.emit()
        pump(0.2)
        self.assertEqual(self.repo.list_all()[0]["status"], "pending")  # 未执行
        self.assertEqual(self.repo.list_send_logs(), [])               # 无日志产生

    def test_timeout_close_keeps_window_and_recovers(self):
        """慢任务导致等待超时：close 被拒绝、窗口存活、线程未被杀；任务结束后重试收尾成功。"""
        import threading
        release = threading.Event()
        original_run = self.win.scheduler.run_due

        def slow_run(*a, **kw):
            release.wait(timeout=15)
            return original_run(*a, **kw)

        self.win.scheduler.run_due = slow_run
        self.win.SHUTDOWN_WAIT_MS = 200  # 缩短等待便于测试
        self.win.SHUTDOWN_RETRY_INTERVAL_MS = 100
        self.win.show(); pump(0.02)
        self.win.trigger_schedule.emit()
        self.assertTrue(wait_until(lambda: self.win.scheduler_worker._busy, timeout=5))
        with patch.object(QMessageBox, "warning"):
            closed = self.win.close()  # 超时 → event.ignore()
        self.assertFalse(closed)                     # 关闭被拒绝
        self.assertTrue(self.win.isVisible())        # 窗口保持存活
        self.assertTrue(self.win.scheduler_runner.thread.isRunning())  # 线程未被杀
        release.set()                                # 慢任务收尾
        self.assertTrue(wait_until(
            lambda: self.win.scheduler_runner.thread.isFinished()
            and self.win.sync_runner.thread.isFinished(), timeout=10))
        self.assertTrue(wait_until(lambda: not self.win.isVisible(), timeout=10))  # 重试后自动关闭

    def test_shutdown_retry_limit_keeps_window(self):
        """多次重试仍超时：达到上限后停止重试并保持窗口，明确提示，不 terminate。"""
        import threading
        release = threading.Event()
        self.addCleanup(release.set)

        def slow_run(*a, **kw):
            release.wait(timeout=30)
            return []

        self.win.scheduler.run_due = slow_run
        self.win.SHUTDOWN_WAIT_MS = 100
        self.win.SHUTDOWN_RETRY_INTERVAL_MS = 50
        self.win.show(); pump(0.02)
        self.win.trigger_schedule.emit()
        self.assertTrue(wait_until(lambda: self.win.scheduler_worker._busy, timeout=5))
        with patch.object(QMessageBox, "warning") as warn:
            self.assertFalse(self.win.close())
            self.assertTrue(wait_until(lambda: warn.called, timeout=15))
        self.assertTrue(self.win.isVisible())
        self.assertTrue(self.win.scheduler_runner.thread.isRunning())
        self.assertFalse(self.win._shutdown_timer.isActive())  # 达上限停止重试
        self.assertEqual(self.win._shutdown_retries, self.win.SHUTDOWN_RETRY_LIMIT)
        release.set()
        self.assertTrue(wait_until(
            lambda: self.win.scheduler_runner.thread.isFinished(), timeout=10))


if __name__ == "__main__":
    unittest.main()