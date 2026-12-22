"""0.1.3 新增测试：稳定性修复与界面验收。

覆盖：
- P0 并发导入原子去重（≥6 线程，线程异常必须传递到主测试线程）；
- P0 恢复状态与日志同事务原子化（数据库故障注入全回滚）；
- P1 sending 任务禁止编辑/删除（数据层保护）；
- P1 独立进程认领防重复（subprocess 真多进程）；
- P1 重试语义参数化（max_retries=0/1/3，不含首次执行）。

所有发送均为模拟发送器，测试不连接任何外部平台。
"""
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from taskpilot.database import Database
from taskpilot.models import Task
from taskpilot.repository import TaskRepository
from taskpilot.services.node_service import NodeService
from taskpilot.services.scheduler import TaskScheduler, SCHEDULED_AT_FORMAT
from taskpilot.services.settings_service import SettingsService
from taskpilot.services.sync_service import SyncService

NOW = datetime(2026, 12, 21, 10, 0, 0)
PAST = "2020-01-01T00:00:00"


def fmt(dt: datetime) -> str:
    return dt.strftime(SCHEDULED_AT_FORMAT)


class BaseCase(unittest.TestCase):
    # 0.1.4 数据适配：单机单节点规则下，测试库统一配置节点 wx_a，
    # make_task 默认携带节点 wxid（断言语义不变）。
    NODE_WXID = "wx_a"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db")
        self.repo = TaskRepository(self.db)
        self.settings = SettingsService(self.repo)
        self.node = NodeService(self.db)
        self.node.configure(self.NODE_WXID)

    def tearDown(self):
        self.tmp.cleanup()

    def make_task(self, **kw) -> int:
        defaults = dict(wxid=self.NODE_WXID, group_name="群", message="内容", scheduled_at=PAST)
        defaults.update(kw)
        tid = self.repo.create(Task(**defaults))
        self.assertIsNotNone(tid)
        return tid


class ConcurrentImportTests(BaseCase):
    """P0：并发导入原子去重。线程异常收集后传回主测试线程断言，不依赖 unittest 计数。"""

    def test_concurrent_import_atomic_dedup_8_threads(self):
        item = {"external_task_id": "ATOMIC-1", "wxid": "wx_a", "group_name": "群",
                "message": "内容", "scheduled_at": "2099-01-01T09:00:00"}
        n_threads = 8
        barrier = threading.Barrier(n_threads)
        results, errors = [], []
        lock = threading.Lock()

        def worker():
            try:
                svc = SyncService(TaskRepository(self.db))
                barrier.wait(timeout=10)
                r = svc.import_tasks([item])
                with lock:
                    results.append(r)
            except BaseException as e:  # 异常必须传回主线程，不允许静默吞掉
                with lock:
                    errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(n_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)
        for t in threads:
            self.assertFalse(t.is_alive(), "导入线程未正常结束")
        self.assertEqual(errors, [], f"导入线程出现未处理异常：{errors!r}")
        self.assertEqual(len(results), n_threads)
        self.assertEqual(sum(r["inserted"] for r in results), 1)  # 恰一个新增
        self.assertEqual(sum(r["skipped"] for r in results), n_threads - 1)  # 其余全部跳过
        rows = self.repo.list_all()
        self.assertEqual(len(rows), 1)  # 库中仅一条
        self.assertEqual(rows[0]["external_task_id"], "ATOMIC-1")

    def test_create_conflict_returns_none_other_constraints_still_raise(self):
        """ON CONFLICT 只豁免 external_task_id 唯一冲突，其他约束错误不被吞掉。"""
        tid = self.make_task(external_task_id="DUP-1")
        again = self.repo.create(Task(external_task_id="DUP-1", group_name="群",
                                      message="内容", scheduled_at=PAST))
        self.assertIsNone(again)
        self.assertEqual(len(self.repo.list_all()), 1)
        # NOT NULL 约束错误仍应抛出（group_name=None）
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.create(Task(external_task_id="BAD-1", group_name=None,
                                  message="内容", scheduled_at=PAST))

    def test_sync_service_integrity_error_counted_skipped(self):
        """模拟 create 抛 IntegrityError 的兜底路径：计入 skipped，不向外抛异常。"""
        class BrokenRepo(TaskRepository):
            def create(self, task):
                raise sqlite3.IntegrityError("UNIQUE constraint failed: tasks.external_task_id")

        svc = SyncService(BrokenRepo(self.db))
        # 0.1.4 数据适配：补节点 wxid；返回结构扩键（新增两个 wxid 细分计数，恒为 0）
        r = svc.import_tasks([{"external_task_id": "X1", "wxid": self.NODE_WXID,
                               "group_name": "群", "message": "内容",
                               "scheduled_at": "2099-01-01T09:00:00"}])
        self.assertEqual(r, {"inserted": 0, "skipped": 1,
                             "skipped_wxid_mismatch": 0, "skipped_wxid_empty": 0})


class RecoveryAtomicityTests(BaseCase):
    """P0：恢复状态与恢复日志同事务，数据库故障注入验证全回滚。"""

    def _make_stale(self, tid, claimed_dt, retry_count=0):
        token = f"{fmt(claimed_dt)}#{tid}"
        with self.db.transaction() as c:
            c.execute("UPDATE tasks SET status='sending', claimed_at=?, retry_count=? WHERE id=?",
                      (token, retry_count, tid))
        return token

    def _install_fault_trigger(self):
        """故障注入：任何 send_logs 插入立即 ABORT，模拟日志写入失败。"""
        with self.db.transaction() as c:
            c.execute("""CREATE TRIGGER fail_log_insert BEFORE INSERT ON send_logs
                BEGIN SELECT RAISE(ABORT, '注入故障：日志写入失败'); END""")

    def _remove_fault_trigger(self):
        with self.db.transaction() as c:
            c.execute("DROP TRIGGER fail_log_insert")

    def test_log_failure_rolls_back_state_update(self):
        """日志写入失败 → 状态/重试次数/凭据全部回滚，不出现"状态改了日志缺"。"""
        self.settings.set_max_retries(3)
        tid = self.make_task()
        token = self._make_stale(tid, NOW - timedelta(seconds=301))
        self._install_fault_trigger()
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.recover_stale_task(tid, token, "retry_wait",
                                         next_retry_at=fmt(NOW + timedelta(seconds=60)),
                                         last_error="认领超时", retry_increment=True,
                                         log_detail="认领超时")
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "sending")          # 状态未变
        self.assertEqual(row["claimed_at"], token)          # 凭据未清
        self.assertEqual(row["retry_count"], 0)             # 次数未加
        self.assertIsNone(row["next_retry_at"])             # 重试时间未写
        self.assertEqual(self.repo.list_send_logs(tid), []) # 日志为零
        # 故障解除后恢复成功：状态与日志同时落地
        self._remove_fault_trigger()
        self.assertTrue(self.repo.recover_stale_task(tid, token, "retry_wait",
                                                     next_retry_at=fmt(NOW + timedelta(seconds=60)),
                                                     last_error="认领超时", retry_increment=True,
                                                     log_detail="认领超时"))
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "retry_wait")
        self.assertIsNone(row["claimed_at"])
        logs = self.repo.list_send_logs(tid)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["attempt"], 1)

    def test_scheduler_recovery_under_fault_keeps_sending(self):
        """调度器整轮恢复遇日志故障：异常传出但任务保持 sending，下轮可重新接管。"""
        self.settings.set_max_retries(3)
        tid = self.make_task()
        self._make_stale(tid, NOW - timedelta(seconds=301))
        self._install_fault_trigger()
        sched = TaskScheduler(self.repo)
        with self.assertRaises(sqlite3.IntegrityError):
            sched.run_due(now=NOW)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "sending")
        self.assertEqual(self.repo.list_send_logs(tid), [])
        self._remove_fault_trigger()
        sched.run_due(now=NOW)  # 故障解除后同一任务被正常接管
        row = self.repo.get(tid)
        # 0.1.5 适配（豁免表 A 类）：超时不确定结果接管为 needs_review（原 retry_wait），
        # 任务书 P0 禁止自动重发；故障回滚语义断言不变。
        self.assertEqual(row["status"], "needs_review")
        self.assertEqual(len(self.repo.list_send_logs(tid)), 1)

    def test_default_no_log_keeps_legacy_behavior(self):
        """不传 log_detail 的旧调用路径：只改状态不写日志（兼容 0.1.2 行为）。"""
        tid = self.make_task()
        token = self._make_stale(tid, NOW - timedelta(seconds=301))
        self.assertTrue(self.repo.recover_stale_task(tid, token, "failed", last_error="接管"))
        self.assertEqual(self.repo.get(tid)["status"], "failed")
        self.assertEqual(self.repo.list_send_logs(tid), [])


class SendingProtectionTests(BaseCase):
    """P1：sending（执行中）任务禁止编辑与删除——数据层条件保护，不只靠 UI。"""

    def _make_sending(self, tid):
        token = self.repo.claim_task(tid, fmt(NOW))
        self.assertIsNotNone(token)
        self.assertEqual(self.repo.get(tid)["status"], "sending")
        return token

    def test_update_sending_rejected(self):
        tid = self.make_task()
        self._make_sending(tid)
        changed = Task(id=tid, wxid="wx_x", group_name="改群", message="改内容",
                       scheduled_at=PAST, status="pending")
        self.assertFalse(self.repo.update(changed))  # 数据层拒绝
        row = self.repo.get(tid)
        self.assertEqual(row["group_name"], "群")     # 内容未被改动
        self.assertEqual(row["status"], "sending")    # 状态未被覆盖

    def test_delete_sending_rejected(self):
        tid = self.make_task()
        self._make_sending(tid)
        self.assertFalse(self.repo.delete(tid))
        self.assertIsNotNone(self.repo.get(tid))      # 任务仍在

    def test_service_raises_clear_chinese_error(self):
        from taskpilot.services.task_service import TaskService
        svc = TaskService(self.repo)
        tid = self.make_task()
        self._make_sending(tid)
        with self.assertRaises(ValueError) as cm:
            svc.update(Task(id=tid, group_name="改群", message="改内容", scheduled_at=PAST, status="pending"))
        self.assertIn("正在执行中", str(cm.exception))
        with self.assertRaises(ValueError) as cm2:
            svc.delete(tid)
        self.assertIn("正在执行中", str(cm2.exception))

    def test_non_sending_update_delete_still_work(self):
        tid = self.make_task()
        self.assertTrue(self.repo.update(Task(id=tid, wxid="wx_a", group_name="新群",
                                              message="新内容", scheduled_at=PAST, status="pending")))
        self.assertEqual(self.repo.get(tid)["group_name"], "新群")
        self.assertTrue(self.repo.delete(tid))
        self.assertIsNone(self.repo.get(tid))

    def test_finalize_then_edit_allowed(self):
        """执行完成（终态）后恢复可编辑可删除。"""
        tid = self.make_task()
        TaskScheduler(self.repo).run_due(now=NOW)
        self.assertEqual(self.repo.get(tid)["status"], "simulated")
        self.assertTrue(self.repo.update(Task(id=tid, group_name="终态后改", message="内容",
                                              scheduled_at=PAST, status="simulated")))
        self.assertTrue(self.repo.delete(tid))


class MultiProcessClaimTests(BaseCase):
    """P1：两个独立 Python 进程（subprocess）同抢一个到期任务，恰一成功。"""

    def test_two_processes_single_claim_winner(self):
        import subprocess
        import sys
        tid = self.make_task()
        root = Path(__file__).resolve().parent.parent
        worker = root / "tests" / "_claim_worker.py"
        ready_dir = Path(self.tmp.name) / "ready"
        ready_dir.mkdir()
        outs = [Path(self.tmp.name) / f"out_{i}.txt" for i in range(2)]
        procs = []
        for i in range(2):
            procs.append(subprocess.Popen(
                [sys.executable, "-X", "utf8", str(worker),
                 str(Path(self.tmp.name) / "test.db"), str(tid), fmt(NOW),
                 str(ready_dir), str(i), str(outs[i])],
                cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE))
        for p in procs:
            stdout, stderr = p.communicate(timeout=30)
            self.assertEqual(p.returncode, 0,
                             f"子进程异常退出：{stderr.decode('utf-8', 'replace')}")
        tokens = [o.read_text(encoding="utf-8") for o in outs]
        winners = [t for t in tokens if t]
        self.assertEqual(len(winners), 1, f"应恰有一个进程认领成功，实际：{tokens!r}")
        self.assertEqual(sum(1 for t in tokens if not t), 1)  # 另一进程正常跳过（空结果）
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "sending")
        self.assertEqual(row["claimed_at"], winners[0])
        self.assertEqual(self.repo.list_send_logs(tid), [])  # 无重复发送日志

    def test_two_processes_full_scheduler_single_send(self):
        """两个独立进程各跑一轮完整调度（模拟发送）：只发送一次、日志仅一条。"""
        import subprocess
        import sys
        tid = self.make_task()
        root = Path(__file__).resolve().parent.parent
        script = (
            "import sys; sys.path.insert(0, sys.argv[1]);"
            "from pathlib import Path;"
            "from taskpilot.database import Database;"
            "from taskpilot.repository import TaskRepository;"
            "from taskpilot.services.scheduler import TaskScheduler;"
            "from datetime import datetime;"
            "repo = TaskRepository(Database(Path(sys.argv[2])));"
            "outcomes = TaskScheduler(repo).run_due(now=datetime(2026,12,21,10,0,0));"
            "print(len(outcomes))"
        )
        db_path = str(Path(self.tmp.name) / "test.db")
        procs = [subprocess.Popen([sys.executable, "-X", "utf8", "-c", script,
                                   str(root), db_path], cwd=str(root),
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                 for _ in range(2)]
        counts = []
        for p in procs:
            stdout, stderr = p.communicate(timeout=30)
            self.assertEqual(p.returncode, 0, stderr.decode("utf-8", "replace"))
            counts.append(int(stdout.decode().strip()))
        self.assertEqual(sorted(counts), [0, 1])  # 一进程执行、另一进程跳过
        self.assertEqual(self.repo.get(tid)["status"], "simulated")
        self.assertEqual(len(self.repo.list_send_logs(tid)), 1)  # 零重复日志


class RetrySemanticsTests(BaseCase):
    """P1：max_retries=最多重试次数（不含首次执行）。参数化 0/1/3。

    总执行次数上限 = 1 + max_retries；达上限进入 failed 终态后永不再执行。
    与 SettingsDialog 提示、README、状态机文档定义一致。
    """

    class CountingFailSender:
        def __init__(self):
            self.calls = 0

        def send(self, wxid, group, message):
            from taskpilot.models import SendResult
            self.calls += 1
            return SendResult(False, f"模拟持续失败（第 {self.calls} 次）", True)

    def _run_to_exhaustion(self, max_retries):
        self.settings.set_max_retries(max_retries)
        tid = self.make_task()
        sender = self.CountingFailSender()
        sched = TaskScheduler(self.repo, sender=sender)
        t = NOW
        for _ in range(max_retries + 1):  # 首次 + max_retries 次重试
            sched.run_due(now=t)
            t += timedelta(days=1)  # 每次推进足够时间，确保重试全部到期
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(sender.calls, 1 + max_retries)  # 总执行=1+max_retries
        self.assertEqual(row["retry_count"], max_retries)
        self.assertEqual(len(self.repo.list_send_logs(tid)), 1 + max_retries)
        # 终态后永不再执行
        self.assertEqual(sched.run_due(now=t + timedelta(days=30)), [])
        self.assertEqual(sender.calls, 1 + max_retries)
        return tid, sender

    def test_max_retries_0(self):
        self._run_to_exhaustion(0)  # 首次失败即终态，总执行 1 次

    def test_max_retries_1(self):
        self._run_to_exhaustion(1)  # 首次 + 1 次重试 = 2 次

    def test_max_retries_3(self):
        self._run_to_exhaustion(3)  # 首次 + 3 次重试 = 4 次

    def test_success_on_last_allowed_retry(self):
        """max_retries=3 时第 4 次执行（最后一次重试机会）成功仍被接受。"""
        from test_reliability import FlakySender  # unittest discover 将 tests 目录加入 sys.path
        self.settings.set_max_retries(3)
        tid = self.make_task()
        sender = FlakySender(fail_times=3)
        sched = TaskScheduler(self.repo, sender=sender)
        t = NOW
        for _ in range(4):
            sched.run_due(now=t)
            t += timedelta(days=1)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "simulated")
        self.assertEqual(sender.calls, 4)
        self.assertEqual([l["attempt"] for l in self.repo.list_send_logs(tid)], [1, 2, 3, 4])


if __name__ == "__main__":
    unittest.main()