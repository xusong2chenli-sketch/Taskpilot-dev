"""0.1.2 新增测试：调度可靠性 / wxid 账号管理 / 失败重试 / 并发认领 / 崩溃恢复 / 迁移保留。

说明：
- 后台线程的 GUI 行为（QThread/信号）依赖 PySide6，当前开发机未安装，未实机验证；
  服务层线程安全用 threading 多线程并发测试覆盖（Database 每操作独立连接）。
- 所有发送均为模拟发送器，测试不连接任何外部平台。
"""
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from taskpilot.database import Database, SCHEMA
from taskpilot.migrations import SCHEMA_VERSION, get_user_version
from taskpilot.models import Task, SendResult
from taskpilot.repository import TaskRepository
from taskpilot.services.account_service import AccountRepository, AccountService
from taskpilot.services.node_service import NodeService
from taskpilot.services.scheduler import TaskScheduler, SCHEDULED_AT_FORMAT
from taskpilot.services.settings_service import SettingsService
from taskpilot.services.sync_service import SyncService, MockTaskAdapter

NOW = datetime(2026, 12, 21, 10, 0, 0)
PAST = "2020-01-01T00:00:00"


def fmt(dt: datetime) -> str:
    return dt.strftime(SCHEDULED_AT_FORMAT)


class BaseCase(unittest.TestCase):
    # 0.1.4 数据适配：单机单节点规则下，测试库统一配置节点 wx_node，
    # make_task 默认携带节点 wxid（断言语义不变；空 wxid 兼容测试按新规则改写并记录豁免）。
    NODE_WXID = "wx_node"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db")
        self.repo = TaskRepository(self.db)
        self.settings = SettingsService(self.repo)
        self.accounts = AccountService(AccountRepository(self.db))
        self.node = NodeService(self.db, accounts=self.accounts)
        self.node.configure(self.NODE_WXID)

    def tearDown(self):
        self.tmp.cleanup()

    def make_task(self, **kw) -> int:
        defaults = dict(wxid=self.NODE_WXID, group_name="群", message="内容", scheduled_at=PAST)
        defaults.update(kw)
        return self.repo.create(Task(**defaults))


class FlakySender:
    """前 fail_times 次返回可重试失败，之后成功。"""
    def __init__(self, fail_times=1):
        self.fail_times = fail_times
        self.calls = 0

    def send(self, wxid, group, message):
        self.calls += 1
        if self.calls <= self.fail_times:
            return SendResult(False, f"模拟临时失败（第 {self.calls} 次）", True)
        return SendResult(True, "[模拟发送] 成功。未实际发送。", True)


class AlwaysFailSender:
    def __init__(self):
        self.calls = 0

    def send(self, wxid, group, message):
        self.calls += 1
        return SendResult(False, "模拟持续失败", True)


class ClaimTests(BaseCase):
    """原子认领与多实例防重复。"""

    def test_claim_only_once(self):
        tid = self.make_task()
        token = self.repo.claim_task(tid, fmt(NOW))
        self.assertIsNotNone(token)
        self.assertEqual(self.repo.get(tid)["status"], "sending")
        self.assertIsNone(self.repo.claim_task(tid, fmt(NOW)))  # 第二次认领失败

    def test_claim_future_task_fails(self):
        tid = self.make_task(scheduled_at=fmt(NOW + timedelta(hours=1)))
        self.assertIsNone(self.repo.claim_task(tid, fmt(NOW)))

    def test_concurrent_claim_single_winner(self):
        """多线程（各自独立连接）同抢一个任务：只有一个认领成功。"""
        tid = self.make_task()
        results, lock = [], threading.Lock()
        barrier = threading.Barrier(8)

        def worker():
            repo = TaskRepository(self.db)  # 每线程独立仓储；Database 每操作独立连接
            barrier.wait()
            token = repo.claim_task(tid, fmt(NOW))
            with lock:
                results.append(token)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads: t.start()
        for t in threads: t.join(timeout=10)
        self.assertEqual(sum(1 for r in results if r is not None), 1)
        self.assertEqual(self.repo.get(tid)["status"], "sending")

    def test_two_schedulers_no_duplicate_send(self):
        """两个调度器实例（模拟多程序实例）先后扫描：任务只发送一次、日志仅一条。"""
        tid = self.make_task()
        sender = FlakySender(fail_times=0)
        s1 = TaskScheduler(self.repo, sender=sender)
        s2 = TaskScheduler(self.repo, sender=FlakySender(fail_times=0))
        self.assertEqual(len(s1.run_due(now=NOW)), 1)
        self.assertEqual(s2.run_due(now=NOW), [])
        self.assertEqual(sender.calls, 1)
        self.assertEqual(len(self.repo.list_send_logs(tid)), 1)

    def test_finalize_rejects_stale_token(self):
        """认领凭据不符（任务已被恢复接管）时终态写入失败，不覆盖新状态。"""
        tid = self.make_task()
        token = self.repo.claim_task(tid, fmt(NOW))
        self.assertTrue(self.repo.recover_stale_task(tid, token, "failed", last_error="接管"))
        self.assertFalse(self.repo.finalize_task(tid, token, "simulated", True, "迟到结果"))
        self.assertEqual(self.repo.get(tid)["status"], "failed")
        self.assertEqual(self.repo.list_send_logs(tid), [])  # 迟到的成功结果未写日志


class StateMachineTests(BaseCase):
    """状态流转与结果一致性。"""

    def test_success_flow(self):
        tid = self.make_task()
        outcomes = TaskScheduler(self.repo).run_due(now=NOW)
        row = self.repo.get(tid)
        self.assertEqual(outcomes[0]["status"], "simulated")
        self.assertEqual(row["status"], "simulated")
        self.assertIsNone(row["claimed_at"])  # 终态后认领凭据清空
        logs = self.repo.list_send_logs(tid)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["attempt"], 1)  # 日志与执行次数关联

    def test_failure_without_retry_setting_is_final(self):
        """兼容语义：未配置 max_retries（=0）时失败直接终态（0.1.1 行为保留）。"""
        tid = self.make_task()
        TaskScheduler(self.repo, sender=AlwaysFailSender()).run_due(now=NOW)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["retry_count"], 0)
        self.assertEqual(row["last_error"], "模拟持续失败")

    def test_non_retryable_error_is_final_even_with_retries(self):
        self.settings.set_max_retries(3)
        tid = self.make_task(message="")  # Mock：空消息 → retryable=False
        TaskScheduler(self.repo).run_due(now=NOW)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["retry_count"], 0)


class RetryTests(BaseCase):
    """失败重试：次数、退避时间、上限终态、不无限重试。"""

    def test_retry_wait_then_success(self):
        self.settings.set_max_retries(3)
        tid = self.make_task()
        sender = FlakySender(fail_times=1)
        sched = TaskScheduler(self.repo, sender=sender)
        sched.run_due(now=NOW)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "retry_wait")
        self.assertEqual(row["retry_count"], 1)
        self.assertEqual(row["next_retry_at"], fmt(NOW + timedelta(seconds=60)))
        self.assertEqual(row["last_error"], "模拟临时失败（第 1 次）")
        # 未到重试时间：不执行
        self.assertEqual(sched.run_due(now=NOW + timedelta(seconds=30)), [])
        self.assertEqual(sender.calls, 1)
        # 到期：重试成功
        outcomes = sched.run_due(now=NOW + timedelta(seconds=60))
        self.assertEqual(outcomes[0]["status"], "simulated")
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "simulated")
        self.assertIsNone(row["next_retry_at"])
        logs = self.repo.list_send_logs(tid)
        self.assertEqual([l["attempt"] for l in logs], [1, 2])

    def test_retry_limit_reaches_final_failed(self):
        self.settings.set_max_retries(2)
        tid = self.make_task()
        sender = AlwaysFailSender()
        sched = TaskScheduler(self.repo, sender=sender)
        t = NOW
        sched.run_due(now=t)                                   # 尝试1 → retry_wait(1)
        t += timedelta(seconds=60); sched.run_due(now=t)       # 尝试2 → retry_wait(2)
        t += timedelta(seconds=120); sched.run_due(now=t)      # 尝试3 → failed（达上限）
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["retry_count"], 2)
        self.assertEqual(sender.calls, 3)  # 初次 + 2 次重试，不再无限执行
        self.assertEqual(sched.run_due(now=t + timedelta(days=1)), [])
        self.assertEqual(sender.calls, 3)
        self.assertEqual(len(self.repo.list_send_logs(tid)), 3)

    def test_linear_backoff_growth(self):
        self.settings.set_max_retries(3)
        tid = self.make_task()
        sched = TaskScheduler(self.repo, sender=AlwaysFailSender())
        sched.run_due(now=NOW)
        self.assertEqual(self.repo.get(tid)["next_retry_at"], fmt(NOW + timedelta(seconds=60)))
        t2 = NOW + timedelta(seconds=60)
        sched.run_due(now=t2)
        self.assertEqual(self.repo.get(tid)["next_retry_at"], fmt(t2 + timedelta(seconds=120)))


class RecoveryTests(BaseCase):
    """崩溃恢复：sending 遗留任务的超时接管。"""

    def _make_stale(self, tid, claimed_dt, retry_count=0):
        """模拟程序崩溃：手工置 sending + 过期认领凭据。"""
        with self.db.transaction() as c:
            c.execute("UPDATE tasks SET status='sending', claimed_at=?, retry_count=? WHERE id=?",
                      (f"{fmt(claimed_dt)}#{tid}", retry_count, tid))

    def test_stale_sending_recovered_to_needs_review(self):
        """0.1.5 适配（豁免表 A 类，原 test_stale_sending_recovered_to_retry_wait）：
        任务书 P0 明令超时不确定结果不得自动重试——恢复目标由 retry_wait 改为
        needs_review；测试意图（超时接管、不立即重发、日志可追溯）不变。"""
        self.settings.set_max_retries(3)
        tid = self.make_task()
        self._make_stale(tid, NOW - timedelta(seconds=301))  # 默认超时 300 秒
        sender = FlakySender(fail_times=0)
        outcomes = TaskScheduler(self.repo, sender=sender).run_due(now=NOW)
        row = self.repo.get(tid)
        # 转 needs_review：不自动重试、不被本轮调度领取、发送器零调用
        self.assertEqual(row["status"], "needs_review")
        self.assertEqual(row["retry_count"], 0)  # 结果不确定，不计重试次数
        self.assertIn("认领超时", row["last_error"])
        self.assertIn("人工核验", row["review_reason"])
        self.assertEqual(outcomes, [])
        self.assertEqual(sender.calls, 0)
        self.assertEqual(len(self.repo.list_send_logs(tid)), 1)  # 恢复事件有日志可追溯
        # 后续多轮调度也不得自动领取 needs_review
        sched = TaskScheduler(self.repo, sender=sender)
        for delta in (60, 600, 86400):
            self.assertEqual(sched.run_due(now=NOW + timedelta(seconds=delta)), [])
        self.assertEqual(sender.calls, 0)
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")

    def test_stale_sending_at_limit_also_needs_review(self):
        """0.1.5 适配（豁免表 A 类，原 test_stale_sending_at_limit_recovered_to_failed）：
        达重试上限的超时任务同样结果不确定，不得直接判 failed 终态，
        一律 needs_review 等人工核验（任务书：不能把不确定当普通 failed）。"""
        self.settings.set_max_retries(1)
        tid = self.make_task()
        self._make_stale(tid, NOW - timedelta(seconds=301), retry_count=1)
        TaskScheduler(self.repo).run_due(now=NOW)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "needs_review")
        self.assertIn("认领超时", row["last_error"])

    def test_recent_sending_not_touched(self):
        tid = self.make_task()
        self._make_stale(tid, NOW - timedelta(seconds=10))  # 未超时：可能是存活实例正在执行
        TaskScheduler(self.repo).run_due(now=NOW)
        self.assertEqual(self.repo.get(tid)["status"], "sending")

    def test_recovery_never_auto_resends(self):
        """0.1.5 适配（豁免表 A 类，原 test_recovery_then_retry_succeeds）：
        原用例验证"恢复后自动重试成功"，与任务书"不确定结果不自动重发"根本冲突；
        改为验证恢复后绝不自动重发，人工确认未发送重新入队后才允许再次执行。"""
        self.settings.set_max_retries(3)
        tid = self.make_task()
        self._make_stale(tid, NOW - timedelta(seconds=301))
        sender = FlakySender(fail_times=0)
        sched = TaskScheduler(self.repo, sender=sender)
        sched.run_due(now=NOW)
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")
        outcomes = sched.run_due(now=NOW + timedelta(seconds=60))
        self.assertEqual(outcomes, [])          # 不自动重发
        self.assertEqual(sender.calls, 0)
        # 人工确认未发送 → 重新入队（数据层条件更新模拟核验服务动作）
        with self.db.transaction() as c:
            cur = c.execute("""UPDATE tasks SET status='pending', next_retry_at=NULL,
                review_reason=NULL, updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND status='needs_review'""", (tid,))
            self.assertEqual(cur.rowcount, 1)
        outcomes = sched.run_due(now=NOW + timedelta(seconds=120))
        self.assertEqual(outcomes[0]["status"], "simulated")
        self.assertEqual(self.repo.get(tid)["status"], "simulated")
        self.assertEqual(sender.calls, 1)       # 仅人工确认后执行一次


class AccountTests(BaseCase):
    """wxid 账号管理：增改 / 启停 / 匹配 / 未注册报错 / 禁止静默错配。"""

    def test_add_and_update(self):
        aid = self.accounts.add("wx_a", display_name="账号A", note="备注")
        self.accounts.update(aid, "wx_a", display_name="账号A改", note="新备注")
        row = self.accounts.repo.get(aid)
        self.assertEqual(row["display_name"], "账号A改")
        self.assertEqual(row["note"], "新备注")
        self.assertEqual(row["enabled"], 1)  # 修改保留启用状态

    def test_add_empty_or_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            self.accounts.add("  ")
        self.accounts.add("wx_a")
        with self.assertRaises(ValueError):
            self.accounts.add("wx_a")

    def test_update_to_existing_wxid_rejected(self):
        a = self.accounts.add("wx_a"); b = self.accounts.add("wx_b")
        with self.assertRaises(ValueError):
            self.accounts.update(b, "wx_a")

    def test_set_enabled_and_list(self):
        # 0.1.4 数据适配：基类已建节点档案（列表首行），按 ID 定位新增档案验证启停两态
        aid = self.accounts.add("wx_a")
        self.accounts.set_enabled(aid, False)
        self.assertEqual(self.accounts.repo.get(aid)["enabled"], 0)
        self.accounts.set_enabled(aid, True)
        self.assertEqual(self.accounts.repo.get(aid)["enabled"], 1)
        self.assertIn("wx_a", [r["wxid"] for r in self.accounts.list_all()])

    def test_match_success(self):
        self.accounts.add("wx_a")
        ok, reason, account = self.accounts.match_for_task("wx_a")
        self.assertTrue(ok); self.assertEqual(account["wxid"], "wx_a")

    def test_match_unregistered_fails_explicitly(self):
        ok, reason, account = self.accounts.match_for_task("wx_none")
        self.assertFalse(ok); self.assertIsNone(account)
        self.assertIn("未注册", reason)

    def test_match_empty_wxid_rejected(self):
        # 0.1.4 根本矛盾改写（豁免记录）：0.1.3 空 wxid 兼容放行已废除，
        # 空 wxid 一律拒绝且不分配任何账号（原 test_match_empty_wxid_compat）。
        ok, reason, account = self.accounts.match_for_task("")
        self.assertFalse(ok); self.assertIsNone(account)
        self.assertIn("为空", reason)

    def test_scheduler_unregistered_wxid_fails_no_send(self):
        sender = FlakySender(fail_times=0)
        tid = self.make_task(wxid="wx_none")
        outcomes = TaskScheduler(self.repo, sender=sender).run_due(now=NOW)
        self.assertEqual(outcomes[0]["status"], "intercepted")
        # 0.1.4 措辞适配（豁免记录）：节点精确匹配校验先于账号档案匹配，
        # 非节点 wxid 的拒绝原因为"不一致"（原断言为"未注册"）。
        self.assertIn("不一致", outcomes[0]["detail"])
        self.assertEqual(sender.calls, 0)  # 未发送，绝不静默错配
        self.assertEqual(self.repo.get(tid)["status"], "intercepted")

    def test_scheduler_disabled_account_fails_no_send(self):
        self.settings.set_max_retries(3)  # 停用错误也不可重试
        # 0.1.4 数据适配（豁免记录）：任务 wxid 必须等于节点；将节点改为 wx_a 后
        # 经档案数据层停用（节点服务禁止停用当前节点，数据层直改模拟历史停用档案）。
        self.node.change_node("wx_a")
        aid = next(r["id"] for r in self.accounts.list_all() if r["wxid"] == "wx_a")
        self.accounts.set_enabled(aid, False)
        sender = FlakySender(fail_times=0)
        tid = self.make_task(wxid="wx_a")
        outcomes = TaskScheduler(self.repo, sender=sender).run_due(now=NOW)
        self.assertEqual(outcomes[0]["status"], "intercepted")
        self.assertIn("停用", outcomes[0]["detail"])
        self.assertEqual(sender.calls, 0)

    def test_scheduler_registered_account_succeeds(self):
        self.node.change_node("wx_a")  # 0.1.4 数据适配：任务 wxid 必须等于节点
        tid = self.make_task(wxid="wx_a")
        outcomes = TaskScheduler(self.repo).run_due(now=NOW)
        self.assertEqual(outcomes[0]["status"], "simulated")
        self.assertEqual(self.repo.get(tid)["status"], "simulated")

    def test_empty_wxid_task_rejected_no_send(self):
        # 0.1.4 根本矛盾改写（豁免记录）：0.1.3 空 wxid 任务"未指定账号"仍可模拟发送，
        # 新规则空 wxid 拒绝执行：failed 终态 + 明确拒绝原因 + 未调用发送器
        #（原 test_empty_wxid_task_logs_unassigned_note）。
        sender = FlakySender(fail_times=0)
        tid = self.make_task(wxid="")
        outcomes = TaskScheduler(self.repo, sender=sender).run_due(now=NOW)
        self.assertFalse(outcomes[0]["success"])
        self.assertEqual(outcomes[0]["status"], "intercepted")
        self.assertIn("为空", outcomes[0]["detail"])
        self.assertEqual(sender.calls, 0)
        self.assertEqual(self.repo.get(tid)["status"], "intercepted")
        self.assertIn("为空", self.repo.get(tid)["last_error"])


class SyncRepeatTests(BaseCase):
    """多次同步不产生重复任务；并发导入亦然。"""

    def test_repeated_sync_no_duplicates(self):
        # 0.1.4 数据适配：Mock 示例任务 wxid 须等于节点才可导入（断言不变）
        adapter = MockTaskAdapter(records=[{"external_task_id": "MOCK-001", "wxid": self.NODE_WXID,
                                            "group_name": "模拟测试群", "message": "模拟消息",
                                            "scheduled_at": "2099-01-01T09:00:00"}])
        svc = SyncService(self.repo, adapter=adapter)
        first = svc.sync_now()
        self.assertEqual(first["inserted"], 1)
        for _ in range(3):
            again = svc.sync_now()
            self.assertEqual(again["inserted"], 0)
            self.assertEqual(again["skipped"], 1)
        self.assertEqual(len(self.repo.list_all()), 1)

    def test_concurrent_import_no_duplicates(self):
        item = {"external_task_id": "C1", "wxid": self.NODE_WXID, "group_name": "群",
                "message": "内容", "scheduled_at": "2099-01-01T09:00:00"}
        barrier = threading.Barrier(6)
        results, lock = [], threading.Lock()

        def worker():
            svc = SyncService(TaskRepository(self.db))
            barrier.wait()
            r = svc.import_tasks([item])
            with lock:
                results.append(r["inserted"])

        threads = [threading.Thread(target=worker) for _ in range(6)]
        for t in threads: t.start()
        for t in threads: t.join(timeout=10)
        self.assertEqual(sum(results), 1)
        self.assertEqual(len(self.repo.list_all()), 1)


class BackgroundSafetyTests(BaseCase):
    """后台执行的服务层安全性（GUI 线程行为无 PySide6 环境，未实机验证）。"""

    def test_scheduler_runs_in_worker_thread(self):
        tid = self.make_task()
        outcomes, errors = [], []

        def worker():
            try:
                outcomes.extend(TaskScheduler(self.repo).run_due(now=NOW))
            except Exception as e:
                errors.append(e)

        t = threading.Thread(target=worker); t.start(); t.join(timeout=10)
        self.assertEqual(errors, [])
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(self.repo.get(tid)["status"], "simulated")

    def test_sync_and_schedule_concurrent_no_loss(self):
        """同步与调度在不同线程并发运行：无异常、无重复、结果一致。
        注：Mock 适配器样例任务计划时间在 2099 年（未到期），调度侧另建到期任务验证。"""
        due_id = self.make_task()
        errors = []
        barrier = threading.Barrier(2)

        def sync_worker():
            try:
                barrier.wait()
                # 0.1.4 数据适配：Mock 示例任务 wxid 须等于节点才可导入
                adapter = MockTaskAdapter(records=[{"external_task_id": "MOCK-001",
                                                    "wxid": self.NODE_WXID, "group_name": "模拟测试群",
                                                    "message": "模拟消息",
                                                    "scheduled_at": "2099-01-01T09:00:00"}])
                svc = SyncService(TaskRepository(self.db), adapter=adapter)
                for _ in range(5):
                    svc.sync_now()
            except Exception as e:
                errors.append(e)

        def schedule_worker():
            try:
                barrier.wait()
                sched = TaskScheduler(TaskRepository(self.db))
                for _ in range(5):
                    sched.run_due(now=datetime(2099, 1, 1))
                    time.sleep(0.01)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=sync_worker), threading.Thread(target=schedule_worker)]
        for t in threads: t.start()
        for t in threads: t.join(timeout=15)
        self.assertEqual(errors, [])
        rows = self.repo.list_all()
        self.assertEqual(len(rows), 2)  # 5 次同步只导入 1 条 + 预置到期任务 1 条
        synced = [r for r in rows if r["source"] == "api"]
        self.assertEqual(len(synced), 1)
        self.assertEqual(synced[0]["status"], "pending")  # 2099 年未到期，不应被执行
        due = self.repo.get(due_id)
        self.assertEqual(due["status"], "simulated")
        self.assertEqual(len(self.repo.list_send_logs(due_id)), 1)  # 只发送一次

    def test_reentrant_guard(self):
        tid = self.make_task()
        sched = TaskScheduler(self.repo)
        sched._running = True  # 模拟上一轮未结束
        self.assertEqual(sched.run_due(now=NOW), [])
        sched._running = False
        self.assertEqual(len(sched.run_due(now=NOW)), 1)


class MigrationV2Tests(BaseCase):
    """v1 → v2 升级数据保留、幂等、新列默认值。"""

    def test_v1_db_upgrade_preserves_data(self):
        # 构造 0.1.1 结构（v1）：tasks 无 retry 列、send_logs 无 attempt、无 wx_accounts
        path = Path(self.tmp.name) / "v1.db"
        conn = sqlite3.connect(path)
        conn.executescript("""
        CREATE TABLE tasks (
         id INTEGER PRIMARY KEY AUTOINCREMENT, external_task_id TEXT UNIQUE,
         wxid TEXT NOT NULL DEFAULT '', group_name TEXT NOT NULL, message TEXT NOT NULL,
         scheduled_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
         source TEXT NOT NULL DEFAULT 'manual',
         created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE send_logs (
         id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, success INTEGER NOT NULL,
         detail TEXT NOT NULL, simulated INTEGER NOT NULL DEFAULT 1,
         created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL,
         updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        PRAGMA user_version = 1;
        """)
        conn.execute("INSERT INTO tasks(wxid,group_name,message,scheduled_at,status) VALUES('wx_old','旧群','旧消息','2099-01-01T09:00:00','simulated')")
        conn.execute("INSERT INTO send_logs(task_id,success,detail) VALUES(1,1,'旧日志')")
        conn.execute("INSERT INTO app_settings(key,value) VALUES('sync_interval_seconds','60')")
        conn.commit(); conn.close()
        db = Database(path)  # 升级打开
        repo = TaskRepository(db)
        row = repo.get(1)
        self.assertEqual(row["group_name"], "旧群")
        self.assertEqual(row["status"], "simulated")  # 旧终态保持，不自动重排
        self.assertEqual(row["retry_count"], 0)
        self.assertIsNone(row["claimed_at"])
        self.assertEqual(repo.list_send_logs()[0]["detail"], "旧日志")
        self.assertIsNone(repo.list_send_logs()[0]["attempt"])
        self.assertEqual(repo.get_setting("sync_interval_seconds"), "60")
        conn = sqlite3.connect(path)
        try:
            self.assertEqual(get_user_version(conn), SCHEMA_VERSION)
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("wx_accounts", tables)
        finally:
            conn.close()
        Database(path)  # 幂等重开

    def test_v0_db_upgrade_to_v2_preserves_data(self):
        path = Path(self.tmp.name) / "v0.db"
        conn = sqlite3.connect(path)
        conn.executescript("""
        CREATE TABLE tasks (
         id INTEGER PRIMARY KEY AUTOINCREMENT, external_task_id TEXT UNIQUE,
         wxid TEXT NOT NULL DEFAULT '', group_name TEXT NOT NULL, message TEXT NOT NULL,
         scheduled_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
         source TEXT NOT NULL DEFAULT 'manual',
         created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE send_logs (
         id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, success INTEGER NOT NULL,
         detail TEXT NOT NULL, simulated INTEGER NOT NULL DEFAULT 1,
         created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL,
         updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        """)  # user_version 缺省 0
        conn.execute("INSERT INTO tasks(group_name,message,scheduled_at) VALUES('v0群','v0消息','2099-01-01T09:00:00')")
        conn.commit(); conn.close()
        repo = TaskRepository(Database(path))
        self.assertEqual(repo.get(1)["group_name"], "v0群")
        self.assertEqual(repo.get(1)["retry_count"], 0)
        conn = sqlite3.connect(path)
        try: self.assertEqual(get_user_version(conn), SCHEMA_VERSION)
        finally: conn.close()


class SearchFilterTests(BaseCase):
    """界面筛选的数据层：状态筛选、群名/wxid 模糊搜索。"""

    def test_search_by_status_and_keywords(self):
        a = self.make_task(wxid="wx_a", group_name="研发一群")
        b = self.make_task(wxid="wx_b", group_name="市场二群")
        self.repo.set_status(b, "failed")
        self.assertEqual([r["id"] for r in self.repo.search_tasks(status="failed")], [b])
        self.assertEqual([r["id"] for r in self.repo.search_tasks(group_keyword="研发")], [a])
        self.assertEqual([r["id"] for r in self.repo.search_tasks(wxid_keyword="wx_b")], [b])
        self.assertEqual(len(self.repo.search_tasks()), 2)
        self.assertEqual(self.repo.search_tasks(group_keyword="%"), [])  # 通配符按字面匹配


class SettingsV2Tests(BaseCase):
    """重试/超时配置：默认、持久化、钳制、启动默认写入。"""

    def test_defaults_and_persistence(self):
        self.assertEqual(self.settings.get_max_retries(), 0)  # 无设置时兼容旧语义
        self.assertEqual(self.settings.get_retry_backoff(), 60)
        self.assertEqual(self.settings.get_claim_timeout(), 300)
        self.assertEqual(self.settings.set_max_retries(5), 5)
        self.assertEqual(SettingsService(self.repo).get_max_retries(), 5)

    def test_clamp_and_invalid(self):
        self.assertEqual(self.settings.set_max_retries(99), 10)
        self.assertEqual(self.settings.set_max_retries(-3), 0)
        self.assertEqual(self.settings.set_max_retries("abc"), 3)

    def test_ensure_app_defaults_not_overwrite(self):
        self.settings.set_max_retries(7)
        self.settings.ensure_app_defaults()
        self.assertEqual(self.settings.get_max_retries(), 7)  # 不覆盖用户设置
        self.assertEqual(self.repo.get_setting("sync_interval_seconds"), "30")


if __name__ == "__main__":
    unittest.main()
