"""TP-ENG-001-R1 调度引擎扩展测试。

覆盖新增能力：
- cancel_task：取消 pending/retry_wait/paused 任务
- intercepted 状态：wxid 校验拦截（空/不匹配/停用）
- pause/resume：调度器暂停与恢复
- count_by_status：按状态计数
- SchedulerStatusService：运行状态快照
- last_error 追踪：各失败路径写入 scheduler.last_error
"""
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from taskpilot.database import Database
from taskpilot.models import Task, SendResult
from taskpilot.repository import TaskRepository
from taskpilot.services.account_service import AccountRepository, AccountService
from taskpilot.services.node_service import NodeService
from taskpilot.services.scheduler import TaskScheduler, SCHEDULED_AT_FORMAT
from taskpilot.services.scheduler_status import SchedulerStatusService
from taskpilot.services.settings_service import SettingsService

NOW = datetime(2026, 12, 21, 10, 0, 0)
PAST = "2020-01-01T00:00:00"
NODE_WXID = "wx_node"


def fmt(dt: datetime) -> str:
    return dt.strftime(SCHEDULED_AT_FORMAT)


class FlakySender:
    """前 fail_times 次返回可重试失败，之后成功。"""
    def __init__(self, fail_times=1):
        self.fail_times = fail_times
        self.calls = 0

    def send(self, wxid, group_name, message):
        self.calls += 1
        if self.calls <= self.fail_times:
            return SendResult(success=False, detail="临时失败", simulated=True, retryable=True)
        return SendResult(success=True, detail="OK", simulated=True)


class BaseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db")
        self.repo = TaskRepository(self.db)
        self.settings = SettingsService(self.repo)
        self.accounts = AccountService(AccountRepository(self.db))
        self.node = NodeService(self.db, accounts=self.accounts)
        self.node.configure(NODE_WXID)

    def tearDown(self):
        self.tmp.cleanup()

    def make_task(self, **kw) -> int:
        defaults = dict(wxid=NODE_WXID, group_name="群", message="内容", scheduled_at=PAST)
        defaults.update(kw)
        return self.repo.create(Task(**defaults))


# ================= cancel_task =================

class CancelTaskTests(BaseCase):
    """cancel_task：将 pending/retry_wait 任务置为 cancelled。"""

    def test_cancel_pending(self):
        tid = self.make_task()
        self.assertTrue(self.repo.cancel_task(tid))
        self.assertEqual(self.repo.get(tid)["status"], "cancelled")
        self.assertEqual(self.repo.get(tid)["last_error"], "用户取消任务")

    def test_cancel_retry_wait(self):
        tid = self.make_task()
        self.repo.set_status(tid, "retry_wait")
        self.assertTrue(self.repo.cancel_task(tid))
        self.assertEqual(self.repo.get(tid)["status"], "cancelled")

    def test_cancel_already_completed_fails(self):
        tid = self.make_task()
        self.repo.set_status(tid, "simulated")
        self.assertFalse(self.repo.cancel_task(tid))
        self.assertEqual(self.repo.get(tid)["status"], "simulated")

    def test_cancel_sending_fails(self):
        tid = self.make_task()
        self.repo.set_status(tid, "sending")
        self.assertFalse(self.repo.cancel_task(tid))
        self.assertEqual(self.repo.get(tid)["status"], "sending")

    def test_cancel_nonexistent_task(self):
        self.assertFalse(self.repo.cancel_task(99999))


# ================= intercepted 状态 =================

class InterceptedStatusTests(BaseCase):
    """wxid 校验失败 → intercepted（区别于 failed=执行失败）。"""

    def test_empty_wxid_intercepted(self):
        sender = FlakySender(fail_times=0)
        tid = self.make_task(wxid="")
        outcomes = TaskScheduler(self.repo, sender=sender).run_due(now=NOW)
        self.assertEqual(outcomes[0]["status"], "intercepted")
        self.assertEqual(self.repo.get(tid)["status"], "intercepted")
        self.assertEqual(sender.calls, 0)

    def test_mismatch_wxid_intercepted(self):
        sender = FlakySender(fail_times=0)
        tid = self.make_task(wxid="wx_other")
        outcomes = TaskScheduler(self.repo, sender=sender).run_due(now=NOW)
        self.assertEqual(outcomes[0]["status"], "intercepted")
        self.assertEqual(self.repo.get(tid)["status"], "intercepted")
        self.assertEqual(sender.calls, 0)

    def test_spaces_only_wxid_intercepted(self):
        sender = FlakySender(fail_times=0)
        tid = self.make_task(wxid="   ")
        outcomes = TaskScheduler(self.repo, sender=sender).run_due(now=NOW)
        self.assertEqual(outcomes[0]["status"], "intercepted")
        self.assertEqual(sender.calls, 0)


# ================= pause / resume =================

class PauseResumeTests(BaseCase):
    """调度器暂停后 run_due 返回空；恢复后正常调度。"""

    def test_pause_blocks_scheduling(self):
        tid = self.make_task()
        sched = TaskScheduler(self.repo)
        sched.pause()
        self.assertTrue(sched.is_paused())
        outcomes = sched.run_due(now=NOW)
        self.assertEqual(outcomes, [])
        self.assertEqual(self.repo.get(tid)["status"], "pending")

    def test_resume_restores_scheduling(self):
        tid = self.make_task()
        sched = TaskScheduler(self.repo)
        sched.pause()
        self.assertEqual(sched.run_due(now=NOW), [])
        sched.resume()
        self.assertFalse(sched.is_paused())
        outcomes = sched.run_due(now=NOW)
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0]["status"], "simulated")

    def test_initial_state_not_paused(self):
        sched = TaskScheduler(self.repo)
        self.assertFalse(sched.is_paused())


# ================= count_by_status =================

class CountByStatusTests(BaseCase):
    """count_by_status：按状态统计任务数量。"""

    def test_count_empty(self):
        self.assertEqual(self.repo.count_by_status("pending"), 0)
        self.assertEqual(self.repo.count_by_status("failed"), 0)

    def test_count_mixed(self):
        self.make_task()  # pending
        t2 = self.make_task()
        t3 = self.make_task()
        self.repo.set_status(t2, "simulated")
        self.repo.set_status(t3, "failed")
        self.assertEqual(self.repo.count_by_status("pending"), 1)
        self.assertEqual(self.repo.count_by_status("simulated"), 1)
        self.assertEqual(self.repo.count_by_status("failed"), 1)
        self.assertEqual(self.repo.count_by_status("cancelled"), 0)


# ================= SchedulerStatusService =================

class SchedulerStatusTests(BaseCase):
    """SchedulerStatusService.get_status() 返回运行状态快照。"""

    def test_initial_status(self):
        sched = TaskScheduler(self.repo)
        svc = SchedulerStatusService(sched, self.repo)
        status = svc.get_status()
        self.assertFalse(status["is_paused"])
        self.assertEqual(status["pending_count"], 0)
        self.assertEqual(status["sending_count"], 0)
        self.assertIsNone(status["last_run_at"])
        self.assertIsNone(status["last_error"])

    def test_status_after_run(self):
        self.make_task()
        sched = TaskScheduler(self.repo)
        svc = SchedulerStatusService(sched, self.repo)
        sched.run_due(now=NOW)
        status = svc.get_status()
        self.assertEqual(status["simulated_count"], 1)
        self.assertIsNotNone(status["last_run_at"])

    def test_status_reflects_pause(self):
        sched = TaskScheduler(self.repo)
        svc = SchedulerStatusService(sched, self.repo)
        sched.pause()
        self.assertTrue(svc.get_status()["is_paused"])
        sched.resume()
        self.assertFalse(svc.get_status()["is_paused"])

    def test_status_counts_multiple(self):
        self.make_task()  # pending
        t2 = self.make_task()
        t3 = self.make_task()
        self.repo.set_status(t2, "failed")
        self.repo.set_status(t3, "intercepted")
        sched = TaskScheduler(self.repo)
        svc = SchedulerStatusService(sched, self.repo)
        status = svc.get_status()
        self.assertEqual(status["pending_count"], 1)
        self.assertEqual(status["failed_count"], 1)
        self.assertEqual(status["intercepted_count"], 1)


# ================= last_error 追踪 =================

class LastErrorTrackingTests(BaseCase):
    """scheduler.last_error 在各失败路径被正确写入。"""

    def test_intercepted_sets_last_error(self):
        tid = self.make_task(wxid="wx_wrong")
        sched = TaskScheduler(self.repo)
        sched.run_due(now=NOW)
        self.assertIsNotNone(sched.last_error)
        self.assertIn("拦截", sched.last_error)

    def test_empty_wxid_sets_last_error(self):
        tid = self.make_task(wxid="")
        sched = TaskScheduler(self.repo)
        sched.run_due(now=NOW)
        self.assertIsNotNone(sched.last_error)
        self.assertIn("拦截", sched.last_error)

    def test_successful_run_no_error(self):
        self.make_task()
        sched = TaskScheduler(self.repo)
        self.assertIsNone(sched.last_error)
        sched.run_due(now=NOW)
        # 成功后 last_error 仍为 None（不被覆盖）
        self.assertIsNone(sched.last_error)

    def test_failed_send_sets_last_error(self):
        """发送器返回不可重试失败 → status=failed, last_error 记录原因。"""
        class PermanentFailSender:
            def __init__(self):
                self.calls = 0
            def send(self, wxid, group, msg):
                self.calls += 1
                return SendResult(success=False, detail="永久错误", simulated=True, retryable=False)
        sender = PermanentFailSender()
        self.make_task()
        sched = TaskScheduler(self.repo, sender=sender)
        sched.run_due(now=NOW)
        self.assertIsNotNone(sched.last_error)
        self.assertIn("发送失败", sched.last_error)


# ================= run_due 设置 last_run_at =================

class LastRunAtTests(BaseCase):
    """run_due 执行后 last_run_at 被更新。"""

    def test_last_run_at_set(self):
        self.make_task()
        sched = TaskScheduler(self.repo)
        self.assertIsNone(sched.last_run_at)
        sched.run_due(now=NOW)
        self.assertIsNotNone(sched.last_run_at)

    def test_last_run_at_not_set_when_paused(self):
        self.make_task()
        sched = TaskScheduler(self.repo)
        sched.pause()
        sched.run_due(now=NOW)
        self.assertIsNone(sched.last_run_at)


if __name__ == "__main__":
    unittest.main()
