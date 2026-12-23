# -*- coding: utf-8 -*-
"""TP-UI-003 界面专项测试：工作台六区布局交互（任务书 §6/§7）。

offscreen 离屏渲染驱动真实 PySide6 控件：空数据四卡为 0、三种筛选、
选择联动详情/账簿、条目详情对话框、日志级别筛选/导出/清空禁用、
控制按钮真实服务与安全边界（在途/待核验/终态不可操作）、长文本、
窄窗抽屉切换、异常不崩溃、顶栏双平台状态与同步按钮联动。
全部使用临时 SQLite 与合成数据；QMessageBox/文件对话框以桩替换防阻塞；
不触网、不含真实凭据。offscreen 不等同真实桌面交互（DPI/托盘等另行标注）。
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog
    from PySide6.QtCore import QCoreApplication, QSize
    from PySide6.QtGui import QResizeEvent
    PYSIDE_AVAILABLE = True
except ImportError:
    PYSIDE_AVAILABLE = False

if PYSIDE_AVAILABLE:
    from taskpilot.database import Database
    from taskpilot.models import Task
    from taskpilot.repository import TaskRepository
    from taskpilot.services.node_service import NodeService
    from taskpilot.ui.main_window import MainWindow
    from taskpilot.ui.pages import dashboard_page as dp
    from taskpilot.time_utils import business_now

# TP-INT-001 夹具适配（非放宽断言）：夹具"今日"须与统计实现同口径（Asia/Shanghai），
# 否则系统时区非北京时（如 UTC 凌晨）夹具日期与业务日期错日导致假失败。
TODAY = business_now().strftime("%Y-%m-%d")
PAST = "2020-01-01T00:00:00"
FUTURE = "2099-01-01T09:00:00"


def pump(seconds: float = 0.05):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.005)


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：工作台界面测试跳过（未验证）")
class WorkbenchUiBase(unittest.TestCase):
    NODE_WXID = "wxid_wb_ui"

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "wb_ui.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(self.NODE_WXID)
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            self.win = MainWindow(self.repo)
            pump(0.02)
        self.win.schedule_timer.stop()
        self.win.sync_timer.stop()
        self.page = self.win.pages["dashboard"]

    def tearDown(self):
        self.win.schedule_timer.stop(); self.win.sync_timer.stop()
        self.win.scheduler_runner.stop(wait_ms=5000)
        self.win.sync_runner.stop(wait_ms=5000)
        self.win.platform_runner.stop(wait_ms=5000)
        self.win.deleteLater()
        pump(0.05)
        self.tmp.cleanup()

    def make_task(self, **kw) -> int:
        defaults = dict(wxid=self.NODE_WXID, group_name="群", message="内容",
                        scheduled_at=f"{TODAY}T09:00:00")
        defaults.update(kw)
        return self.repo.create(Task(**defaults))

    def add_execution(self, task_id, attempt, status, detail="演示详情", simulated=1):
        with self.db.transaction() as c:
            cur = c.execute("""INSERT INTO send_executions(task_id, attempt, node_wxid,
                idempotency_key, status, simulated, detail)
                VALUES(?,?,?,?,?,?,?)""",
                (task_id, attempt, self.NODE_WXID, f"idem-{task_id}-{attempt}",
                 status, simulated, detail))
            return int(cur.lastrowid)


class EmptyStateTests(WorkbenchUiBase):
    def test_empty_cards_zero_and_hints(self):
        """§6-2 空状态：四卡为 0、列表/账簿/日志空提示，不虚构数字。"""
        self.page.refresh()
        for card in (self.page.card_today, self.page.card_success,
                     self.page.card_failed, self.page.card_waiting):
            self.assertEqual(card.value_label.text(), "0")
        self.assertIn("全库任务 0", self.page.extra_stats.text())
        self.assertEqual(self.page.table.rowCount(), 0)
        self.assertFalse(self.page.empty.isHidden())
        self.assertEqual(self.page.ledger_table.rowCount(), 0)
        self.assertFalse(self.page.ledger_empty.isHidden())
        self.assertEqual(self.page.log_table.rowCount(), 0)
        self.assertFalse(self.page.log_empty.isHidden())
        self.assertEqual(self.page.detail_title.text(), "未选择任务")


class FilterTests(WorkbenchUiBase):
    def test_keyword_filter(self):
        self.make_task(title="每日职位推送", external_task_id="API-001")
        self.make_task(title="周报通知", external_task_id="API-002")
        self.page.search_edit.setText("职位")
        self.assertEqual(self.page.table.rowCount(), 1)
        self.assertIn("职位", self.page.table.item(0, 1).text())
        self.page.search_edit.setText("不存在XYZ")
        self.assertEqual(self.page.table.rowCount(), 0)

    def test_status_filter(self):
        self.make_task(title="待发送任务")
        bad = self.make_task(title="失败任务"); self.repo.set_status(bad, "failed")
        self.page.status_combo.setCurrentIndex(self.page.status_combo.findData("failed"))
        self.assertEqual(self.page.table.rowCount(), 1)
        self.assertEqual(self.page.table.item(0, 8).text(), str(bad))

    def test_platform_filter(self):
        """§3.4 平台筛选：hnwb 无前缀 / sxjob 前缀 / 本地手工无外部编号。"""
        h = self.make_task(title="hnwb任务", external_task_id="9001")
        s = self.make_task(title="sxjob任务", external_task_id="sxjob:9001")
        m = self.make_task(title="手工任务")
        self.page.platform_combo.setCurrentIndex(self.page.platform_combo.findData("sxjob"))
        self.assertEqual(self.page.table.rowCount(), 1)
        self.assertEqual(self.page.table.item(0, 8).text(), str(s))
        self.assertEqual(self.page.table.item(0, 2).text(), "sxjob.net")
        self.page.platform_combo.setCurrentIndex(self.page.platform_combo.findData("hnwb"))
        self.assertEqual(self.page.table.rowCount(), 1)
        self.assertEqual(self.page.table.item(0, 8).text(), str(h))
        self.page.platform_combo.setCurrentIndex(self.page.platform_combo.findData("manual"))
        self.assertEqual(self.page.table.rowCount(), 1)
        self.assertEqual(self.page.table.item(0, 8).text(), str(m))
        self.assertEqual(self.page.table.item(0, 2).text(), "本地手工")


class DetailLedgerTests(WorkbenchUiBase):
    def test_selection_links_detail_and_progress(self):
        """§6-4 切换任务详情：进度/计数来自真实执行记录。"""
        tid = self.make_task(title="账簿任务", external_task_id="API-LED")
        self.add_execution(tid, 1, "simulated")
        self.add_execution(tid, 2, "failed", detail="演示失败原因")
        self.page.refresh()
        self.page._select_row_by_id(tid)
        self.assertIn("账簿任务", self.page.detail_title.text())
        self.assertIn("API-LED", self.page.detail_title.text())
        self.assertEqual(self.page.progress_bar.value(), 100)
        self.assertIn("完成 2 / 总量 2", self.page.progress_label.text())
        self.assertIn("成功 1", self.page.count_labels["success"].text())
        self.assertIn("失败 1", self.page.count_labels["failed"].text())
        self.assertEqual(self.page.ledger_table.rowCount(), 2)
        self.assertEqual(self.page.ledger_table.item(0, 2).text(), "已模拟发送")
        self.assertEqual(self.page.ledger_table.item(1, 2).text(), "失败")

    def test_needs_review_highlight_no_quick_resend(self):
        """§6-10 待核验突出提示，不按普通失败处理、不提供快捷重发。"""
        tid = self.make_task(title="核验任务")
        self.add_execution(tid, 1, "needs_review", detail="结果不确定", simulated=0)
        self.repo.set_status(tid, "needs_review")
        self.page.refresh()
        self.page._select_row_by_id(tid)
        self.assertFalse(self.page.review_hint.isHidden())
        self.assertIn("需人工核验", self.page.review_hint.text())
        self.assertEqual(self.page.ledger_table.item(0, 4).text(), "需人工核验，勿直接重发")
        self.assertIn("需人工核验 1", self.page.count_labels["review"].text())

    def test_ledger_double_click_opens_entry_dialog(self):
        """§6-5 条目查看：双击账簿行打开完整内容对话框（桩替换防模态阻塞）。"""
        tid = self.make_task(title="条目任务", message="完整消息第一行\n第二行")
        self.add_execution(tid, 1, "simulated")
        self.page.refresh()
        self.page._select_row_by_id(tid)
        with patch.object(dp, "ExecutionDetailDialog") as Dlg:
            self.page.ledger_table.doubleClicked.emit(
                self.page.ledger_table.model().index(0, 0))
            self.assertTrue(Dlg.called)
            entry = Dlg.call_args[0][1]
            self.assertEqual(entry["full_message"], "完整消息第一行\n第二行")
            self.assertEqual(entry["seq"], 1)

    def test_task_double_click_opens_task_detail(self):
        tid = self.make_task(title="双击任务")
        self.page.refresh()
        self.page._select_row_by_id(tid)
        with patch("taskpilot.ui.main_window.TaskDetailDialog") as Dlg:
            self.page.table.doubleClicked.emit(self.page.table.model().index(0, 0))
            self.assertTrue(Dlg.called)
            self.assertEqual(Dlg.call_args[0][1]["id"], tid)


class LogPanelTests(WorkbenchUiBase):
    def test_level_filter(self):
        """§6-6 日志级别筛选：错误级只显示失败事件。"""
        tid = self.make_task()
        self.repo.add_send_log(tid, True, "模拟成功明细", simulated=True)
        self.repo.add_send_log(tid, False, "演示失败明细", simulated=True)
        self.page.log_level_combo.setCurrentIndex(self.page.log_level_combo.findData("error"))
        self.assertGreaterEqual(self.page.log_table.rowCount(), 1)
        for i in range(self.page.log_table.rowCount()):
            self.assertEqual(self.page.log_table.item(i, 1).text(), "错误")
        self.page.log_level_combo.setCurrentIndex(self.page.log_level_combo.findData(""))
        self.assertGreaterEqual(self.page.log_table.rowCount(), 2)

    def test_export_logs_writes_file(self):
        """§6-6 导出：真实写入 UTF-8 文本，不含密钥。"""
        tid = self.make_task()
        self.repo.add_send_log(tid, True, "导出验证明细", simulated=True)
        out = Path(self.tmp.name) / "export.txt"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(out), "txt")), \
             patch.object(QMessageBox, "information") as info:
            self.page.export_logs()
            self.assertTrue(info.called)
        self.assertTrue(out.exists())
        text = out.read_text(encoding="utf-8")
        self.assertIn("导出验证明细", text)

    def test_clear_log_disabled_with_reason(self):
        """清空日志为追加式审计留存：禁用并说明原因，不做假成功。"""
        self.assertFalse(self.page.clear_log_btn.isEnabled())
        self.assertIn("追加式留存", self.page.clear_log_btn.toolTip())


class ControlBarTests(WorkbenchUiBase):
    def test_buttons_follow_status_boundary(self):
        """§6-8 控制权限边界：在途/待核验/终态任务按钮禁用。"""
        for status in ("sending", "needs_review", "completed", "failed", "simulated"):
            tid = self.make_task(title=f"边界{status}")
            self.repo.set_status(tid, status)
            self.page.refresh()
            self.page._select_row_by_id(tid)
            self.page._refresh_control_bar()
            self.assertFalse(self.page.pause_btn.isEnabled(), status)
            self.assertFalse(self.page.resume_btn.isEnabled(), status)
            self.assertFalse(self.page.stop_btn.isEnabled(), status)

    def test_pause_resume_stop_flow(self):
        """暂停→继续→停止全流转走真实服务并落库。"""
        tid = self.make_task(title="流转任务", scheduled_at=FUTURE)
        self.page.refresh()
        self.page._select_row_by_id(tid)
        self.assertTrue(self.page.pause_btn.isEnabled())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
             patch.object(QMessageBox, "information"):
            self.page.pause_btn.click()
            self.assertEqual(self.repo.get(tid)["status"], "paused")
            self.page._refresh_control_bar()
            self.assertTrue(self.page.resume_btn.isEnabled())
            self.page.resume_btn.click()
            self.assertEqual(self.repo.get(tid)["status"], "pending")
            self.page._refresh_control_bar()
            self.assertTrue(self.page.stop_btn.isEnabled())
            self.page.stop_btn.click()
            self.assertEqual(self.repo.get(tid)["status"], "stopped")

    def test_stop_all_skips_inflight_and_review(self):
        """停止全部：仅停可停任务，在途/待核验/终态绝不打断。"""
        t_pending = self.make_task(title="可停", scheduled_at=FUTURE)
        t_sending = self.make_task(title="在途"); self.repo.set_status(t_sending, "sending")
        t_review = self.make_task(title="待核验"); self.repo.set_status(t_review, "needs_review")
        t_done = self.make_task(title="已完成"); self.repo.set_status(t_done, "completed")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
             patch.object(QMessageBox, "information") as info:
            self.page.stop_all_btn.click()
            self.assertTrue(info.called)
            self.assertIn("已停止 1 条", info.call_args[0][2])
        self.assertEqual(self.repo.get(t_pending)["status"], "stopped")
        self.assertEqual(self.repo.get(t_sending)["status"], "sending")
        self.assertEqual(self.repo.get(t_review)["status"], "needs_review")
        self.assertEqual(self.repo.get(t_done)["status"], "completed")

    def test_manual_sync_calls_real_service_and_disables(self):
        """§6-7 立即同步调真实服务入口；同步期间按钮禁用防重复。"""
        with patch.object(self.win, "manual_sync") as ms:
            self.page._on_manual_sync()
            self.assertTrue(ms.called)
        self.win._manual_sync_pending = True
        self.win._set_sync_btn_enabled(False)
        self.assertFalse(self.page.sync_btn.isEnabled())
        self.assertFalse(self.win.sync_page.sync_btn.isEnabled())
        self.win._manual_sync_pending = False
        self.win._set_sync_btn_enabled(True)
        self.assertTrue(self.page.sync_btn.isEnabled())


class RobustnessTests(WorkbenchUiBase):
    def test_long_text_no_crash(self):
        """§7 异常长文本：列表/账簿摘要截断展示，完整内容可查。"""
        long_msg = "超长内容" * 2000
        tid = self.make_task(title="长" * 300, message=long_msg)
        self.add_execution(tid, 1, "simulated")
        self.page.refresh()
        self.page._select_row_by_id(tid)
        self.assertLessEqual(len(self.page.table.item(0, 1).text()), 41)
        self.assertLessEqual(len(self.page.ledger_table.item(0, 1).text()), 61)
        self.assertEqual(self.page._ledger_entries[0]["full_message"], long_msg)

    def test_narrow_mode_switches_to_tabs(self):
        """§6-11 窄窗：切标签页抽屉，控件不重复创建；恢复宽窗回分栏。"""
        self.page.resize(1280, 800)
        QApplication.sendEvent(self.page, QResizeEvent(QSize(800, 600), QSize(1280, 800)))
        self.assertTrue(self.page._narrow_mode)
        self.assertTrue(self.page.narrow_tabs.isVisible() or not self.page.main_split.isVisible())
        self.assertEqual(self.page.narrow_tabs.count(), 3)
        self.page._switch_narrow("logs")
        self.assertEqual(self.page.narrow_tabs.currentIndex(), 2)
        QApplication.sendEvent(self.page, QResizeEvent(QSize(1280, 800), QSize(800, 600)))
        self.assertFalse(self.page._narrow_mode)
        # 任务卡回到分栏左列容器（QSplitter 直接持有左右容器，层级为卡→左容器→分栏）
        self.assertIs(self.page._task_card.parentWidget(), self.page.main_split.widget(0))
        self.assertIs(self.page._progress_card.parentWidget(), self.page.main_split.widget(1))

    def test_refresh_error_no_crash(self):
        """§7 数据加载异常：统一反馈不崩溃。"""
        with patch.object(self.repo, "workbench_tasks", side_effect=RuntimeError("db down")), \
             patch.object(QMessageBox, "warning") as warn:
            self.page.refresh()
            self.assertTrue(warn.called)

    def test_topbar_platform_chips_real_states(self):
        """§6-9 顶栏双平台状态如实展示；模拟模式醒目标注。"""
        self.win._refresh_topbar()
        self.assertIn("hnwb.net", self.win.topbar.hnwb_chip.text())
        self.assertIn("sxjob.net", self.win.topbar.sxjob_chip.text())
        self.assertIn("未配置", self.win.topbar.hnwb_chip.text())
        self.assertEqual(self.win.topbar.mode_chip.text(), "模拟运行 ▾")
        self.assertIn("未接入", self.win.topbar.license_chip.text())
        states = {"hnwb": {"label": "hnwb.net（任务平台）", "state": "connected_verified",
                           "state_label": "连接正常（只读验证）", "mode_label": "真实只读",
                           "last_sync_at": "", "last_sync_error": ""},
                  "sxjob": {"label": "sxjob.net（职位平台）", "state": "error",
                            "state_label": "同步异常", "mode_label": "模拟",
                            "last_sync_at": "", "last_sync_error": "演示错误"}}
        self.win.topbar.refresh_platforms(states)
        self.assertIn("连接正常", self.win.topbar.hnwb_chip.text())
        self.assertIn("同步异常", self.win.topbar.sxjob_chip.text())  # 单平台异常不影响另一平台


if __name__ == "__main__":
    unittest.main()