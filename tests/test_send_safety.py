"""0.1.5 新增测试：发送安全与可靠性加固（任务书 P0/P1 全覆盖）。

覆盖范围：
- v4 迁移兼容：v3/v0 旧库升级零丢失、历史日志外部标识回填、节点版本补值、重复打开幂等；
- 发送授权幂等：UNIQUE(task_id,attempt) 防重复授权、在途唯一互斥、修改锁/节点不匹配拒绝、
  授权事务故障整体回滚（无半授权状态）；
- 节点修改并发安全：在途租约等待安全完成、等待超时转 needs_review、修改期间禁新发送、
  并发修改互斥、修改异常释放锁、旧节点任务不得在新节点下执行、历史不删除；
- 发送异常安全：发送器异常 → needs_review + 租约释放；终态写入失败兜底释放；
- 崩溃恢复：遗留 sending+活跃租约 → needs_review（不自动重发）、陈旧修改锁清理；
- needs_review 不被 due/retry_ready/claim 任何路径自动领取；
- 人工核验闭环：confirm_sent/confirm_not_sent 状态与日志、原因必填、非待核验拒绝、
  并发核验只有一个成功；
- 多线程并发调度恰一次发送；多进程（subprocess）并发调度执行记录唯一；
- 核验 GUI（offscreen 离屏）：8 列信息、二次确认、原因必填、执行日志查看。

说明：所有发送均为模拟发送器，不连接任何外部平台；offscreen 不等同真实桌面交互。
"""
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from taskpilot.database import Database
from taskpilot.migrations import (SCHEMA_VERSION, NODE_CONFIG_KEY, NODE_CHANGE_LOCK_KEY,
                                  get_user_version)
from taskpilot.models import Task
from taskpilot.repository import TaskRepository
from taskpilot.services.node_service import NodeService
from taskpilot.services.review_service import (ReviewService, ACTION_CONFIRM_SENT,
                                               ACTION_CONFIRM_NOT_SENT)
from taskpilot.services.scheduler import TaskScheduler
from taskpilot.services.send_authorization import SendAuthorizationService, FENCE_KEY_PREFIX

from test_reliability import BaseCase, FlakySender, fmt, NOW, PAST

try:
    from test_gui import GuiBase, PYSIDE_AVAILABLE, pump
except ImportError:  # pragma: no cover - test_gui 始终可导入，防御兜底
    PYSIDE_AVAILABLE = False

if PYSIDE_AVAILABLE:
    from PySide6.QtWidgets import QMessageBox, QInputDialog, QPushButton, QTableWidget
    from taskpilot.ui.main_window import ReviewDialog, ExecutionLogDialog


def _raw_v3_db(path: Path) -> None:
    """手工构造 0.1.4（v3）旧库：含任务/日志/账号/节点配置（无 version 字段）。"""
    conn = sqlite3.connect(path)
    conn.executescript("""
    CREATE TABLE tasks (
     id INTEGER PRIMARY KEY AUTOINCREMENT, external_task_id TEXT UNIQUE,
     wxid TEXT NOT NULL DEFAULT '', group_name TEXT NOT NULL, message TEXT NOT NULL,
     scheduled_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
     source TEXT NOT NULL DEFAULT 'manual',
     created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
     updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
     retry_count INTEGER NOT NULL DEFAULT 0, next_retry_at TEXT, last_error TEXT,
     claimed_at TEXT);
    CREATE TABLE send_logs (
     id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, success INTEGER NOT NULL,
     detail TEXT NOT NULL, simulated INTEGER NOT NULL DEFAULT 1,
     created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, attempt INTEGER);
    CREATE TABLE app_settings (
     key TEXT PRIMARY KEY, value TEXT NOT NULL,
     updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE wx_accounts (
     id INTEGER PRIMARY KEY AUTOINCREMENT, wxid TEXT UNIQUE NOT NULL,
     display_name TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1,
     note TEXT NOT NULL DEFAULT '', instance_tag TEXT NOT NULL DEFAULT '',
     created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
     updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    """)
    conn.execute("INSERT INTO tasks(external_task_id,wxid,group_name,message,scheduled_at,status)"
                 " VALUES('LEGACY-001','wx_legacy','旧群','旧消息','2026-12-01T09:00:00','simulated')")
    conn.execute("INSERT INTO tasks(external_task_id,wxid,group_name,message,scheduled_at,status)"
                 " VALUES('LEGACY-002','wx_legacy','旧群2','旧消息2','2026-12-02T09:00:00','pending')")
    conn.execute("INSERT INTO send_logs(task_id,success,detail,simulated,attempt)"
                 " VALUES(1,1,'[模拟发送] 历史成功日志',1,1)")
    conn.execute("INSERT INTO wx_accounts(wxid,display_name,note) VALUES('wx_legacy','旧节点','历史备注')")
    conn.execute("INSERT INTO app_settings(key,value) VALUES('node_config',?)",
                 (json.dumps({"wxid": "wx_legacy", "state": "configured",
                              "configured_at": "2026-12-01T08:00:00"}, ensure_ascii=False),))
    conn.execute("PRAGMA user_version = 3")
    conn.commit()
    conn.close()


def _raw_v0_db(path: Path) -> None:
    """手工构造 0.1.0/0.1.1（v1 结构、user_version=0）旧库。"""
    conn = sqlite3.connect(path)
    conn.executescript("""
    CREATE TABLE tasks (
     id INTEGER PRIMARY KEY AUTOINCREMENT, external_task_id TEXT UNIQUE,
     wxid TEXT NOT NULL DEFAULT '', group_name TEXT NOT NULL, message TEXT NOT NULL,
     scheduled_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
     source TEXT NOT NULL DEFAULT 'manual',
     created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
     updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE send_logs (
     id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, success INTEGER NOT NULL,
     detail TEXT NOT NULL, simulated INTEGER NOT NULL DEFAULT 1,
     created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE app_settings (
     key TEXT PRIMARY KEY, value TEXT NOT NULL,
     updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    """)
    conn.execute("INSERT INTO tasks(external_task_id,wxid,group_name,message,scheduled_at,status)"
                 " VALUES('V0-001','wx_old','v0群','v0消息','2026-11-01T09:00:00','simulated')")
    conn.execute("INSERT INTO send_logs(task_id,success,detail,simulated) VALUES(1,1,'v0 历史日志',1)")
    conn.commit()
    conn.close()


def _stale_heartbeat(db, task_id, when_str):
    """把任务活跃租约的心跳回填为指定时刻（模拟执行者崩溃/失联后心跳停止）。"""
    with db.transaction() as c:
        c.execute("UPDATE send_leases SET heartbeat_at=? WHERE task_id=? AND released_at IS NULL",
                  (when_str, task_id))


class MigrationV4Tests(unittest.TestCase):
    """v4 迁移兼容：旧库升级零丢失、回填只补空、重复打开幂等。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "legacy.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_v3_upgrade_zero_loss(self):
        _raw_v3_db(self.path)
        db = Database(self.path)
        repo = TaskRepository(db)
        with db.transaction() as c:
            self.assertEqual(get_user_version(c), SCHEMA_VERSION)
            tables = {r[0] for r in c.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        self.assertTrue({"send_executions", "send_leases", "review_logs"} <= tables)
        # 历史任务与日志零丢失、内容不改
        self.assertEqual(len(repo.list_all()), 2)
        t1 = repo.find_external("LEGACY-001")
        self.assertEqual(t1["status"], "simulated")
        self.assertEqual(t1["group_name"], "旧群")
        logs = repo.list_send_logs()
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["detail"], "[模拟发送] 历史成功日志")
        self.assertEqual(logs[0]["external_task_id"], "LEGACY-001")  # 仅回填空值
        self.assertIsNone(logs[0]["execution_id"])  # 历史日志不伪造执行记录
        # 节点配置补 version=1，其余字段原样保留；账号档案保留
        node = NodeService(db).get_node()
        self.assertEqual(node["wxid"], "wx_legacy")
        self.assertEqual(node["state"], "configured")
        self.assertEqual(node["version"], 1)
        with db.transaction() as c:
            acc = c.execute("SELECT * FROM wx_accounts WHERE wxid='wx_legacy'").fetchone()
        self.assertEqual(acc["note"], "历史备注")

    def test_v0_chain_upgrade_zero_loss(self):
        _raw_v0_db(self.path)
        db = Database(self.path)
        repo = TaskRepository(db)
        with db.transaction() as c:
            self.assertEqual(get_user_version(c), SCHEMA_VERSION)
        self.assertEqual(len(repo.list_all()), 1)
        self.assertEqual(repo.find_external("V0-001")["message"], "v0消息")
        logs = repo.list_send_logs()
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["external_task_id"], "V0-001")
        # 无历史账号 → 未配置（不擅自选择节点）
        self.assertEqual(NodeService(db).get_node()["state"], "unconfigured")

    def test_reopen_idempotent(self):
        _raw_v3_db(self.path)
        db = Database(self.path)
        repo = TaskRepository(db)
        before_tasks = repo.list_all()
        before_logs = repo.list_send_logs()
        before_node = repo.get_setting(NODE_CONFIG_KEY)
        db2 = Database(self.path)  # 重复打开：不产生额外变更
        repo2 = TaskRepository(db2)
        self.assertEqual(repo2.list_all(), before_tasks)
        self.assertEqual(repo2.list_send_logs(), before_logs)
        self.assertEqual(repo2.get_setting(NODE_CONFIG_KEY), before_node)
        with db2.transaction() as c:
            self.assertEqual(get_user_version(c), SCHEMA_VERSION)


class AuthorizationIdempotencyTests(BaseCase):
    """统一发送授权：快照/版本/幂等键、重复授权拒绝、锁与节点校验、事务回滚。"""

    def setUp(self):
        super().setUp()
        self.auth = SendAuthorizationService(self.db)

    def test_authorize_grant_snapshot_and_idempotency_key(self):
        tid = self.make_task(external_task_id="EXT-A1")
        token = self.repo.claim_task(tid, fmt(NOW))
        base_version = self.node.get_node()["version"]
        ok, reason, grant = self.auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok, reason)
        self.assertEqual(grant["node_wxid"], self.NODE_WXID)
        self.assertEqual(grant["node_version"], base_version)  # 授权携带当前节点版本快照
        self.assertEqual(grant["idempotency_key"], "EXT-A1#1")
        ex = self.repo.latest_execution(tid)
        self.assertEqual(ex["status"], "authorized")
        self.assertEqual(ex["external_task_id"], "EXT-A1")
        self.assertEqual(ex["node_version"], base_version)
        self.assertEqual(self.repo.active_lease_count(), 1)

    def test_duplicate_attempt_authorization_rejected(self):
        """同一任务同一执行序号重复调度：UNIQUE(task_id,attempt) 拒绝，不产生第二条记录。"""
        tid = self.make_task(external_task_id="EXT-A2")
        token = self.repo.claim_task(tid, fmt(NOW))
        ok, _, _ = self.auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok)
        ok2, reason2, grant2 = self.auth.authorize(tid, token, self.NODE_WXID)
        self.assertFalse(ok2)
        self.assertIsNone(grant2)
        self.assertIn("幂等", reason2)
        self.assertEqual(len(self.repo.list_executions(tid)), 1)
        self.assertEqual(self.repo.active_lease_count(), 1)

    def test_inflight_unique_rejects_second_execution(self):
        """在途唯一索引：前一执行未终结时，即使新分配的执行序号不同也不允许第二个在途授权。"""
        tid = self.make_task()
        token = self.repo.claim_task(tid, fmt(NOW))
        ok, _, grant = self.auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok)
        self.auth.mark_sending(grant["execution_id"])
        ok2, reason2, _ = self.auth.authorize(tid, token, self.NODE_WXID)
        self.assertFalse(ok2)
        self.assertIn("在途", reason2)
        self.assertEqual(len(self.repo.list_executions(tid)), 1)

    def test_authorize_rejected_during_node_change_lock(self):
        tid = self.make_task()
        token = self.repo.claim_task(tid, fmt(NOW))
        self.repo.set_setting(NODE_CHANGE_LOCK_KEY, json.dumps(
            {"started_at": fmt(NOW), "from_wxid": self.NODE_WXID, "to_wxid": "wx_other"}))
        ok, reason, grant = self.auth.authorize(tid, token, self.NODE_WXID)
        self.assertFalse(ok)
        self.assertIsNone(grant)
        self.assertIn("节点修改进行中", reason)
        self.assertEqual(self.repo.list_executions(tid), [])
        self.assertEqual(self.repo.active_lease_count(), 0)

    def test_authorize_rejects_mismatched_and_empty_wxid(self):
        tid = self.make_task()
        token = self.repo.claim_task(tid, fmt(NOW))
        for bad in ("wx_other", "", "   "):
            ok, reason, grant = self.auth.authorize(tid, token, bad)
            self.assertFalse(ok)
            self.assertIsNone(grant)
            self.assertTrue(reason)
        self.assertEqual(self.repo.list_executions(tid), [])

    def test_authorize_rejects_unconfigured_node(self):
        db2 = Database(Path(self.tmp.name) / "empty.db")  # 全新库：节点未配置
        repo2 = TaskRepository(db2)
        tid = repo2.create(Task(wxid="wx_x", group_name="群", message="内容", scheduled_at=PAST))
        token = repo2.claim_task(tid, fmt(NOW))
        ok, reason, grant = SendAuthorizationService(db2).authorize(tid, token, "wx_x")
        self.assertFalse(ok)
        self.assertIsNone(grant)
        self.assertIn("禁止发送", reason)

    def test_authorize_transaction_rollback_on_fault(self):
        """注入执行记录 INSERT 故障：授权整体失败，不残留半授权（无执行记录、无租约）。"""
        tid = self.make_task()
        token = self.repo.claim_task(tid, fmt(NOW))
        with self.db.transaction() as c:
            c.execute("CREATE TRIGGER fail_exec BEFORE INSERT ON send_executions "
                      "BEGIN SELECT RAISE(ABORT,'注入故障：执行记录写入失败'); END")
        ok, _, grant = self.auth.authorize(tid, token, self.NODE_WXID)
        self.assertFalse(ok)
        self.assertIsNone(grant)
        self.assertEqual(self.repo.list_executions(tid), [])
        self.assertEqual(self.repo.active_lease_count(), 0)
        with self.db.transaction() as c:
            c.execute("DROP TRIGGER fail_exec")
        ok2, _, grant2 = self.auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok2)  # 故障排除后正常授权，attempt 未被故障占用
        self.assertEqual(grant2["idempotency_key"], f"task-{tid}#1")

    def test_first_execution_attempt_is_one(self):
        """首次执行：执行序号从 1 开始，与重试计数解耦（复审 P0-1）。"""
        tid = self.make_task(external_task_id="EXT-FIRST")
        token = self.repo.claim_task(tid, fmt(NOW))
        ok, _, grant = self.auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok)
        self.assertEqual(grant["attempt"], 1)
        ex = self.repo.latest_execution(tid)
        self.assertEqual(ex["attempt"], 1)
        self.assertEqual(ex["idempotency_key"], "EXT-FIRST#1")
        # retry_count 与执行序号无关：即使重试计数很大，首次授权仍为 1
        tid2 = self.make_task()
        with self.db.transaction() as c:
            c.execute("UPDATE tasks SET retry_count=5 WHERE id=?", (tid2,))
        token2 = self.repo.claim_task(tid2, fmt(NOW))
        ok2, _, grant2 = self.auth.authorize(tid2, token2, self.NODE_WXID)
        self.assertTrue(ok2)
        self.assertEqual(grant2["attempt"], 1)


class NodeChangeConcurrencyTests(BaseCase):
    """节点修改与发送并发：在途等待/超时转核验/修改互斥/异常释锁/历史保留。"""

    def _inflight(self, tid, heartbeat_at=None):
        """认领+授权+置 sending，模拟一个正在实际发送的在途任务。
        heartbeat_at 非空时把租约心跳回填为该时刻（模拟执行者失联/崩溃）。"""
        token = self.repo.claim_task(tid, fmt(NOW))
        auth = SendAuthorizationService(self.db)
        ok, _, grant = auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok)
        auth.mark_sending(grant["execution_id"])
        if heartbeat_at is not None:
            _stale_heartbeat(self.db, tid, heartbeat_at)
        return token, grant

    def test_change_node_waits_inflight_safe_completion(self):
        """发送开始后修改节点：修改等待在途安全完成（finalize 释放租约）后才提交。"""
        tid = self.make_task()
        token, grant = self._inflight(tid)
        base_version = self.node.get_node()["version"]
        errors = []

        def changer():
            try:
                self.node.change_node("wx_new", lease_wait_seconds=8.0)
            except Exception as e:  # pragma: no cover
                errors.append(e)

        t = threading.Thread(target=changer)
        t.start()
        time.sleep(0.3)  # 修改方已进入等待在途阶段
        self.assertEqual(self.repo.get_setting(NODE_CHANGE_LOCK_KEY) is not None, True)
        # 在途任务安全完成（终态事务同事务释放租约）
        ok = self.repo.finalize_task(tid, token, "simulated", success=True,
                                     detail="[模拟发送] 完成", attempt=1,
                                     execution_id=grant["execution_id"],
                                     execution_status="simulated", lease_id=grant["lease_id"])
        self.assertTrue(ok)
        t.join(timeout=15)
        self.assertFalse(t.is_alive())
        self.assertEqual(errors, [])
        node = self.node.get_node()
        self.assertEqual(node["wxid"], "wx_new")
        self.assertEqual(node["version"], base_version + 1)  # 节点版本递增
        self.assertEqual(self.repo.get(tid)["status"], "simulated")  # 在途结果未被修改覆盖
        self.assertEqual(self.repo.active_lease_count(), 0)
        self.assertIsNone(self.repo.get_setting(NODE_CHANGE_LOCK_KEY))

    def test_change_node_timeout_converts_inflight_to_needs_review(self):
        """在途发送等待超时且执行者心跳失联：转 needs_review（不冒险重发），修改随后提交。"""
        tid = self.make_task()
        self._inflight(tid, heartbeat_at=fmt(NOW - timedelta(seconds=400)))
        result = self.node.change_node("wx_new", lease_wait_seconds=0.2)
        self.assertEqual(result["node"]["wxid"], "wx_new")
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "needs_review")
        self.assertIn("不确定", row["review_reason"])
        self.assertEqual(self.repo.latest_execution(tid)["status"], "needs_review")
        self.assertEqual(self.repo.active_lease_count(), 0)
        self.assertIsNone(self.repo.get_setting(NODE_CHANGE_LOCK_KEY))
        # 转核验后不得被调度自动领取
        sender = FlakySender(fail_times=0)
        sched = TaskScheduler(self.repo, sender=sender)
        self.assertEqual(sched.run_due(now=NOW + timedelta(hours=1)), [])
        self.assertEqual(sender.calls, 0)

    def test_new_send_blocked_while_change_lock_held(self):
        """修改期间禁止启动新发送（复审 P0-3）：锁存在时授权被拒，已认领任务
        安全回队 pending（不计失败），修改锁解除后正常执行。"""
        tid = self.make_task()
        self.repo.set_setting(NODE_CHANGE_LOCK_KEY, json.dumps(
            {"started_at": fmt(NOW), "from_wxid": self.NODE_WXID, "to_wxid": "wx_new"}))
        sender = FlakySender(fail_times=0)
        outcomes = TaskScheduler(self.repo, sender=sender).run_due(now=NOW)
        self.assertEqual(sender.calls, 0)  # 发送器零调用
        self.assertEqual(outcomes[0]["status"], "pending")
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "pending")  # 安全回队，不是 failed
        self.assertEqual(row["retry_count"], 0)  # 不计失败不增重试
        self.assertIsNone(row["claimed_at"])
        self.assertIn("节点修改进行中", row["last_error"])
        self.assertEqual(self.repo.list_executions(tid), [])  # 未产生授权记录
        self.assertEqual(self.repo.active_lease_count(), 0)
        logs = self.repo.list_send_logs(tid)
        self.assertEqual(len(logs), 1)
        self.assertIn("安全回队", logs[0]["detail"])  # 回队可追溯
        # 修改锁解除（模拟修改完成）后正常调度执行
        with self.db.transaction() as c:
            c.execute("DELETE FROM app_settings WHERE key=?", (NODE_CHANGE_LOCK_KEY,))
        sender2 = FlakySender(fail_times=0)
        outcomes2 = TaskScheduler(self.repo, sender=sender2).run_due(now=NOW + timedelta(minutes=1))
        self.assertEqual(outcomes2[0]["status"], "simulated")
        self.assertEqual(sender2.calls, 1)

    def test_requeued_task_executes_after_real_node_change(self):
        """真实节点修改流程（复审 P0-3）：修改期间被拒回队的任务，wxid 匹配
        新节点的修改完成后正常执行；旧节点任务由清扫明确 failed，全程零误发。"""
        tid = self.make_task(external_task_id="EXT-OLD")  # wxid=当前节点（认领可通过）
        self.repo.set_setting(NODE_CHANGE_LOCK_KEY, json.dumps(
            {"started_at": fmt(NOW), "from_wxid": self.NODE_WXID, "to_wxid": "wx_new"}))
        sender = FlakySender(fail_times=0)
        sched = TaskScheduler(self.repo, sender=sender)
        outcomes = sched.run_due(now=NOW)
        self.assertEqual(sender.calls, 0)  # 修改期间零发送
        self.assertEqual(outcomes[0]["status"], "pending")  # 安全回队
        # 完成真实修改（先移除手工锁模拟前一修改结束，change_node 自行加锁）
        with self.db.transaction() as c:
            c.execute("DELETE FROM app_settings WHERE key=?", (NODE_CHANGE_LOCK_KEY,))
        self.node.change_node("wx_new", lease_wait_seconds=0.1)
        self.assertEqual(self.repo.get(tid)["status"], "failed")  # 旧节点任务明确清扫
        self.assertIn("不匹配", self.repo.get(tid)["last_error"])
        # 新节点任务修改完成后正常执行
        new_task = self.make_task(external_task_id="EXT-NEW", wxid="wx_new")
        outcomes2 = sched.run_due(now=NOW + timedelta(minutes=1))
        self.assertEqual(len(outcomes2), 1)
        self.assertEqual(outcomes2[0]["task_id"], new_task)
        self.assertEqual(outcomes2[0]["status"], "simulated")
        self.assertEqual(sender.calls, 1)  # 只发送匹配新节点的任务

    def test_concurrent_change_node_only_one_wins(self):
        """两个线程同时修改节点：互斥锁保证只有一个成功，锁最终释放。"""
        barrier = threading.Barrier(2)
        results, errors = [], []
        lock = threading.Lock()

        def changer(target):
            barrier.wait()
            try:
                r = self.node.change_node(target, lease_wait_seconds=0.1)
                with lock:
                    results.append(r["node"]["wxid"])
            except ValueError as e:
                with lock:
                    errors.append(str(e))

        threads = [threading.Thread(target=changer, args=(w,)) for w in ("wx_a", "wx_b")]
        for t in threads: t.start()
        for t in threads: t.join(timeout=15)
        self.assertEqual(len(results), 1)
        self.assertEqual(len(errors), 1)
        # 拒绝可能发生在两层保护之一：修改锁互斥（并发修改被拒绝），
        # 或事务B条件更新发现节点已变化（并发保护）——都保证只有一个修改生效
        self.assertIn("并发", errors[0])
        self.assertIn(self.node.get_node()["wxid"], ("wx_a", "wx_b"))
        self.assertIsNone(self.repo.get_setting(NODE_CHANGE_LOCK_KEY))

    def test_change_node_exception_releases_lock(self):
        """修改事务中注入异常：锁必须释放（不永久阻塞发送），配置回滚不变。"""
        with patch.object(NodeService, "_append_log_conn", side_effect=RuntimeError("注入故障")):
            with self.assertRaises(RuntimeError):
                self.node.change_node("wx_new", lease_wait_seconds=0.1)
        self.assertIsNone(self.repo.get_setting(NODE_CHANGE_LOCK_KEY))
        self.assertEqual(self.node.get_node()["wxid"], self.NODE_WXID)  # 事务B整体回滚
        # 锁释放后发送恢复正常
        tid = self.make_task()
        sender = FlakySender(fail_times=0)
        outcomes = TaskScheduler(self.repo, sender=sender).run_due(now=NOW)
        self.assertEqual(outcomes[0]["status"], "simulated")

    def test_old_node_task_never_sent_under_new_node(self):
        """旧节点未完成任务清扫为 failed（明确处理结果），新节点下绝不执行旧任务。"""
        tid = self.make_task()
        done = self.make_task(status="simulated")
        self.node.change_node("wx_new", lease_wait_seconds=0.1)
        self.assertEqual(self.repo.get(tid)["status"], "failed")
        self.assertIn("不匹配", self.repo.get(tid)["last_error"])
        self.assertEqual(self.repo.get(done)["status"], "simulated")  # 终态不受影响
        sender = FlakySender(fail_times=0)
        self.assertEqual(TaskScheduler(self.repo, sender=sender).run_due(now=NOW), [])
        self.assertEqual(sender.calls, 0)
        # 历史任务与日志不删除
        self.assertEqual(len(self.repo.list_all()), 2)

    def test_change_node_keeps_history_logs(self):
        tid = self.make_task()
        sender = FlakySender(fail_times=0)
        TaskScheduler(self.repo, sender=sender).run_due(now=NOW)
        logs_before = self.repo.list_send_logs()
        self.node.change_node("wx_new", lease_wait_seconds=0.1)
        self.assertEqual(self.repo.list_send_logs(), logs_before)  # 日志零删除零改动
        self.assertEqual(len(self.repo.list_all()), 1)
        self.assertEqual(len(self.node.change_log()) >= 2, True)  # 变更可追溯


class SenderExceptionSafetyTests(BaseCase):
    """发送异常与终态写入失败：租约必须释放，不确定结果转核验。"""

    class ExplodingSender:
        def __init__(self):
            self.calls = 0

        def send(self, wxid, group, message):
            self.calls += 1
            raise RuntimeError("模拟发送器崩溃（结果不确定）")

    def test_sender_exception_needs_review_and_lease_released(self):
        tid = self.make_task(external_task_id="EXT-EX")
        sender = self.ExplodingSender()
        outcomes = TaskScheduler(self.repo, sender=sender).run_due(now=NOW)
        self.assertEqual(sender.calls, 1)
        self.assertEqual(outcomes[0]["status"], "needs_review")
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "needs_review")
        self.assertIn("不确定", row["review_reason"])
        ex = self.repo.latest_execution(tid)
        self.assertEqual(ex["status"], "needs_review")
        self.assertEqual(self.repo.active_lease_count(), 0)  # 异常路径租约已释放
        logs = self.repo.list_send_logs(tid)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["execution_id"], ex["id"])
        self.assertEqual(logs[0]["external_task_id"], "EXT-EX")
        # 后续调度不自动重发
        sender2 = FlakySender(fail_times=0)
        self.assertEqual(TaskScheduler(self.repo, sender=sender2).run_due(
            now=NOW + timedelta(hours=1)), [])
        self.assertEqual(sender2.calls, 0)

    def test_finalize_failure_releases_abandoned_grant(self):
        """终态写入失败（凭据已被接管）：兜底释放在途执行记录与租约，不覆盖新状态。"""
        tid = self.make_task()
        token = self.repo.claim_task(tid, fmt(NOW))
        auth = SendAuthorizationService(self.db)
        ok, _, grant = auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok)
        auth.mark_sending(grant["execution_id"])
        # 模拟接管：凭据变化后旧流程 finalize 失败
        with self.db.transaction() as c:
            c.execute("UPDATE tasks SET claimed_at='taken-over' WHERE id=?", (tid,))
        finalized = self.repo.finalize_task(tid, token, "simulated", success=True,
                                            detail="x", attempt=1,
                                            execution_id=grant["execution_id"],
                                            execution_status="simulated",
                                            lease_id=grant["lease_id"])
        self.assertFalse(finalized)
        released = auth.release_abandoned(grant["execution_id"], grant["lease_id"], "终态写入失败")
        self.assertTrue(released)
        self.assertEqual(self.repo.latest_execution(tid)["status"], "aborted")
        self.assertEqual(self.repo.active_lease_count(), 0)


class CrashRecoverySafetyTests(BaseCase):
    """崩溃遗留恢复：sending+活跃租约 → needs_review；陈旧修改锁清理。"""

    def _make_crash_leftover(self, tid, claimed_dt):
        with self.db.transaction() as c:
            c.execute("UPDATE tasks SET status='sending', claimed_at=? WHERE id=?",
                      (f"{fmt(claimed_dt)}#{tid}", tid))
        token = f"{fmt(claimed_dt)}#{tid}"
        auth = SendAuthorizationService(self.db)
        ok, _, grant = auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok)
        auth.mark_sending(grant["execution_id"])
        # 崩溃后心跳停止：回填为认领时刻（已远超超时阈值），恢复扫描才应接管
        _stale_heartbeat(self.db, tid, fmt(claimed_dt))
        return grant

    def test_crash_leftover_recovered_to_needs_review_with_lease_release(self):
        tid = self.make_task(external_task_id="EXT-CRASH")
        grant = self._make_crash_leftover(tid, NOW - timedelta(seconds=400))
        sender = FlakySender(fail_times=0)
        sched = TaskScheduler(self.repo, sender=sender)
        self.assertEqual(sched.recover_stale(NOW), 1)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "needs_review")
        self.assertEqual(row["retry_count"], 0)  # 不确定结果不计重试
        ex = self.repo.latest_execution(tid)
        self.assertEqual(ex["status"], "needs_review")
        self.assertEqual(self.repo.active_lease_count(), 0)
        with self.db.transaction() as c:
            lease = c.execute("SELECT * FROM send_leases WHERE id=?",
                              (grant["lease_id"],)).fetchone()
        self.assertEqual(lease["release_reason"], "aborted_stale_recovery")
        logs = self.repo.list_send_logs(tid)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["execution_id"], ex["id"])
        self.assertEqual(logs[0]["external_task_id"], "EXT-CRASH")
        self.assertEqual(sender.calls, 0)  # 恢复绝不自动重发

    def test_stale_change_lock_cleaned_fresh_lock_kept(self):
        auth = SendAuthorizationService(self.db)
        old = fmt(NOW - timedelta(seconds=400))
        self.repo.set_setting(NODE_CHANGE_LOCK_KEY, json.dumps({"started_at": old}))
        self.assertTrue(auth.cleanup_stale_lock(NOW, 300))
        self.assertIsNone(self.repo.get_setting(NODE_CHANGE_LOCK_KEY))
        # 有效持有期内的锁不清除（可能是另一实例正在修改）
        self.repo.set_setting(NODE_CHANGE_LOCK_KEY, json.dumps({"started_at": fmt(NOW)}))
        self.assertFalse(auth.cleanup_stale_lock(NOW, 300))
        self.assertIsNotNone(self.repo.get_setting(NODE_CHANGE_LOCK_KEY))

    def test_needs_review_never_auto_claimed(self):
        tid = self.make_task()
        self._make_crash_leftover(tid, NOW - timedelta(seconds=400))
        TaskScheduler(self.repo).recover_stale(NOW)
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")
        self.assertIsNone(self.repo.claim_task(tid, fmt(NOW + timedelta(days=1))))
        self.assertEqual(self.repo.due_tasks(fmt(NOW + timedelta(days=1))), [])
        self.assertEqual(self.repo.retry_ready_tasks(fmt(NOW + timedelta(days=1))), [])
        sender = FlakySender(fail_times=0)
        sched = TaskScheduler(self.repo, sender=sender)
        for delta in (60, 3600, 86400):
            self.assertEqual(sched.run_due(now=NOW + timedelta(seconds=delta)), [])
        self.assertEqual(sender.calls, 0)
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")


class HeartbeatFencingTests(BaseCase):
    """复审 P0-2：执行者心跳存活确认 + 隔离令牌 fencing + v4→v5 迁移。

    核心不变量：
    - 心跳新鲜（执行者存活）的长耗时发送不被超时恢复/节点修改误接管；
    - 接管必轮换隔离令牌：旧执行者续租失败、finalize 失败、兜底释放不误伤新租约；
    - 节点修改不无限阻塞：延长等待后强制接管转人工核验（宁可核验不重发）。
    """

    def _inflight(self, tid, claimed_dt=None):
        claimed_dt = claimed_dt or NOW
        token = self.repo.claim_task(tid, fmt(claimed_dt))
        auth = SendAuthorizationService(self.db)
        ok, _, grant = auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok)
        auth.mark_sending(grant["execution_id"])
        return auth, token, grant

    def test_long_send_alive_heartbeat_not_taken_over(self):
        """认领已超时但执行者心跳新鲜（长耗时真实发送）：不接管、不释放租约。"""
        tid = self.make_task(external_task_id="EXT-ALIVE")
        auth, token, grant = self._inflight(tid, claimed_dt=NOW - timedelta(seconds=400))
        # 执行者存活：心跳刷新为当前真实时间（模拟发送线程持续续租）
        self.assertTrue(auth.heartbeat(grant["lease_id"], grant["fence_token"]))
        sched = TaskScheduler(self.repo, sender=FlakySender(fail_times=0))
        self.assertEqual(sched.recover_stale(NOW), 0)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "sending")  # 仍在途，未被误接管
        self.assertEqual(row["claimed_at"], token)
        self.assertEqual(self.repo.active_lease_count(), 1)
        self.assertEqual(self.repo.latest_execution(tid)["status"], "sending")
        # 心跳陈旧（执行者失联）后才接管转核验
        _stale_heartbeat(self.db, tid, fmt(NOW - timedelta(seconds=400)))
        self.assertEqual(sched.recover_stale(NOW), 1)
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")
        self.assertEqual(self.repo.active_lease_count(), 0)

    def test_takeover_rotates_fence_old_executor_blocked(self):
        """接管轮换隔离令牌：旧执行者续租失败、finalize 失败、不覆盖新状态。"""
        tid = self.make_task()
        auth, token, grant = self._inflight(tid, claimed_dt=NOW - timedelta(seconds=400))
        _stale_heartbeat(self.db, tid, fmt(NOW - timedelta(seconds=400)))
        self.assertFalse(auth.is_fenced(tid, grant["fence_token"]))
        self.assertEqual(TaskScheduler(self.repo).recover_stale(NOW), 1)
        # 旧令牌全部动作被 fencing 拦截
        self.assertTrue(auth.is_fenced(tid, grant["fence_token"]))
        self.assertFalse(auth.heartbeat(grant["lease_id"], grant["fence_token"]))
        finalized = self.repo.finalize_task(
            tid, token, "simulated", success=True, detail="旧执行者迟到结果",
            attempt=grant["attempt"], execution_id=grant["execution_id"],
            execution_status="simulated", lease_id=grant["lease_id"],
            fence_token=grant["fence_token"])
        self.assertFalse(finalized)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "needs_review")  # 新状态未被旧结果覆盖
        self.assertEqual(self.repo.latest_execution(tid)["status"], "needs_review")

    def test_old_executor_release_does_not_free_new_lease(self):
        """接管后重新授权：旧执行者兜底释放（旧令牌）不得误释新执行者租约。"""
        tid = self.make_task()
        auth, token, grant = self._inflight(tid, claimed_dt=NOW - timedelta(seconds=400))
        _stale_heartbeat(self.db, tid, fmt(NOW - timedelta(seconds=400)))
        self.assertEqual(TaskScheduler(self.repo).recover_stale(NOW), 1)
        # 人工确认未发送 → 重新入队 → 新授权（新执行序号+新令牌+新租约）
        self.assertTrue(ReviewService(self.repo).confirm_not_sent(tid, "已核实未发出"))
        token2 = self.repo.claim_task(tid, fmt(NOW))
        ok, _, grant2 = auth.authorize(tid, token2, self.NODE_WXID)
        self.assertTrue(ok)
        self.assertEqual(grant2["attempt"], 2)
        self.assertNotEqual(grant2["fence_token"], grant["fence_token"])
        auth.mark_sending(grant2["execution_id"])
        # 旧执行者迟到的兜底释放：只作用于自己的旧记录（已 needs_review，不被覆盖）
        auth.release_abandoned(grant["execution_id"], grant["lease_id"],
                               "旧执行者迟到兜底", fence_token=grant["fence_token"])
        self.assertEqual(self.repo.active_lease_count(), 1)  # 新租约未被误释
        self.assertEqual(self.repo.latest_execution(tid)["status"], "sending")
        # 新执行者正常完成
        self.assertTrue(self.repo.finalize_task(
            tid, token2, "simulated", success=True, detail="[模拟发送] 完成",
            attempt=grant2["attempt"], execution_id=grant2["execution_id"],
            execution_status="simulated", lease_id=grant2["lease_id"],
            fence_token=grant2["fence_token"]))
        self.assertEqual(self.repo.active_lease_count(), 0)

    def test_heartbeat_thread_beats_and_stops(self):
        """心跳线程：发送期间持续续租；停止事件/被接管后不再续租。"""
        tid = self.make_task()
        auth, token, grant = self._inflight(tid)
        auth_fast = SendAuthorizationService(self.db, heartbeat_interval=0.05)
        before = self.repo.active_lease_heartbeat(tid)
        stop = auth_fast.start_heartbeat(grant["lease_id"], grant["fence_token"])
        try:
            time.sleep(0.25)
            after = self.repo.active_lease_heartbeat(tid)
            self.assertIsNotNone(after)
            self.assertGreaterEqual(after, before)  # 心跳时间戳前进（续租生效）
            stop.set()
            time.sleep(0.15)
            frozen = self.repo.active_lease_heartbeat(tid)
            time.sleep(0.15)
            self.assertEqual(self.repo.active_lease_heartbeat(tid), frozen)  # 停止后不再续租
        finally:
            stop.set()
        # 被接管（令牌轮换+租约释放）后心跳线程自动停跳：
        # 旧令牌 is_fenced 为 True，心跳线程首次续租失败即退出
        self.assertTrue(self.repo.finalize_task(
            tid, token, "needs_review", success=False, detail="模拟接管转核验",
            attempt=grant["attempt"], execution_id=grant["execution_id"],
            execution_status="needs_review", lease_id=grant["lease_id"],
            review_reason="模拟接管", fence_token=grant["fence_token"]))
        with self.db.transaction() as c:
            auth.rotate_fence(c, tid)
        self.assertTrue(auth.is_fenced(tid, grant["fence_token"]))
        stop2 = auth_fast.start_heartbeat(grant["lease_id"], grant["fence_token"])
        time.sleep(0.2)  # 线程首次续租失败（租约已释放+令牌已轮换）自动退出
        self.assertEqual(self.repo.active_lease_count(), 0)
        stop2.set()

    def test_node_change_waits_alive_executor_then_completes(self):
        """节点修改遇到存活执行者：延长等待其安全完成，不误转核验。"""
        tid = self.make_task()
        auth, token, grant = self._inflight(tid)
        stop = SendAuthorizationService(self.db, heartbeat_interval=0.05).start_heartbeat(
            grant["lease_id"], grant["fence_token"])
        errors, results = [], []

        def changer():
            try:
                results.append(self.node.change_node("wx_new", lease_wait_seconds=0.2))
            except Exception as e:  # pragma: no cover
                errors.append(e)

        t = threading.Thread(target=changer)
        t.start()
        time.sleep(0.5)  # 修改方已过首轮等待，进入存活延长等待窗口
        self.assertEqual(self.repo.get(tid)["status"], "sending")  # 未被误接管
        stop.set()
        ok = self.repo.finalize_task(tid, token, "simulated", success=True,
                                     detail="[模拟发送] 完成", attempt=grant["attempt"],
                                     execution_id=grant["execution_id"],
                                     execution_status="simulated", lease_id=grant["lease_id"],
                                     fence_token=grant["fence_token"])
        self.assertTrue(ok)
        t.join(timeout=20)
        self.assertFalse(t.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(results[0]["node"]["wxid"], "wx_new")
        self.assertEqual(self.repo.get(tid)["status"], "simulated")  # 安全完成，未转核验
        self.assertEqual(self.repo.active_lease_count(), 0)
        self.assertIsNone(self.repo.get_setting(NODE_CHANGE_LOCK_KEY))

    def test_node_change_force_takeover_alive_after_extended_wait(self):
        """延长等待后仍未完成：强制接管转核验+fencing，修改不无限阻塞。"""
        tid = self.make_task()
        auth, token, grant = self._inflight(tid)
        auth_fast = SendAuthorizationService(self.db, heartbeat_interval=0.05)
        stop = auth_fast.start_heartbeat(grant["lease_id"], grant["fence_token"])
        try:
            # heartbeat_interval=0.05 → 延长等待窗口 max(0.2, 0.1)=0.2s，
            # 期间心跳持续新鲜，最终 force 接管（旧执行者被 fencing）
            orig_init = SendAuthorizationService.__init__

            def fast_init(self_, db, **kw):
                kw.setdefault("heartbeat_interval", 0.05)
                kw.setdefault("poll_interval", 0.02)
                orig_init(self_, db, **kw)

            with patch.object(SendAuthorizationService, "__init__", fast_init):
                result = self.node.change_node("wx_new", lease_wait_seconds=0.2)
        finally:
            stop.set()
        self.assertEqual(result["node"]["wxid"], "wx_new")
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "needs_review")
        self.assertIn("不确定", row["review_reason"])
        self.assertEqual(self.repo.active_lease_count(), 0)
        self.assertIsNone(self.repo.get_setting(NODE_CHANGE_LOCK_KEY))
        # fencing：旧执行者迟到 finalize 必然失败，不覆盖核验状态
        self.assertTrue(auth.is_fenced(tid, grant["fence_token"]))
        self.assertFalse(self.repo.finalize_task(
            tid, token, "simulated", success=True, detail="迟到结果",
            attempt=grant["attempt"], execution_id=grant["execution_id"],
            execution_status="simulated", lease_id=grant["lease_id"],
            fence_token=grant["fence_token"]))
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")

    def test_v4_to_v5_migration_zero_loss(self):
        """v4 旧库升级 v5：租约增列、活跃租约回填心跳、历史数据零丢失、重开幂等。"""
        path = Path(self.tmp.name) / "v4.db"
        _raw_v3_db(path)
        db4 = Database(path)  # 升级到当前版本后手工回退结构模拟 v4
        repo4 = TaskRepository(db4)
        tid = repo4.find_external("LEGACY-002")["id"]
        token = repo4.claim_task(tid, fmt(NOW))
        auth = SendAuthorizationService(db4)
        ok, _, grant = auth.authorize(tid, token, "wx_legacy")
        self.assertTrue(ok)
        auth.mark_sending(grant["execution_id"])
        # 构造真实 v4 结构：去掉 v5 两列（SQLite 3.35+ DROP COLUMN），版本回置 4
        with db4.transaction() as c:
            c.execute("ALTER TABLE send_leases DROP COLUMN heartbeat_at")
            c.execute("ALTER TABLE send_leases DROP COLUMN fence_token")
            c.execute("PRAGMA user_version = 4")
        tasks_before = repo4.list_all()
        logs_before = repo4.list_send_logs()
        execs_before = repo4.list_executions(tid)
        db5 = Database(path)  # 重新打开触发 v4→v5
        repo5 = TaskRepository(db5)
        with db5.transaction() as c:
            self.assertEqual(get_user_version(c), 5)
            cols = {r[1] for r in c.execute("PRAGMA table_info(send_leases)").fetchall()}
            self.assertTrue({"heartbeat_at", "fence_token"} <= cols)
            lease = c.execute("SELECT * FROM send_leases WHERE id=?",
                              (grant["lease_id"],)).fetchone()
            self.assertEqual(lease["heartbeat_at"], lease["acquired_at"])  # 活跃租约回填
            self.assertIsNone(lease["fence_token"])  # 历史租约令牌为 NULL（无执行者声明）
        self.assertEqual(repo5.list_all(), tasks_before)  # 历史零丢失零改动
        self.assertEqual(repo5.list_send_logs(), logs_before)
        self.assertEqual(repo5.list_executions(tid), execs_before)
        db6 = Database(path)  # 重开幂等
        with db6.transaction() as c:
            self.assertEqual(get_user_version(c), 5)
            lease2 = c.execute("SELECT * FROM send_leases WHERE id=?",
                               (grant["lease_id"],)).fetchone()
            self.assertEqual(dict(lease2), dict(lease))


class ReviewServiceTests(BaseCase):
    """人工核验闭环：状态转换、日志、原因必填、并发防覆盖。"""

    def setUp(self):
        super().setUp()
        self.review = ReviewService(self.repo)

    def _make_needs_review(self, tid):
        token = self.repo.claim_task(tid, fmt(NOW))
        auth = SendAuthorizationService(self.db)
        ok, _, grant = auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok)
        auth.mark_sending(grant["execution_id"])
        reason = "执行超时，实际发送结果不确定"
        self.assertTrue(self.repo.recover_stale_task(
            tid, token, "needs_review", last_error=reason, retry_increment=False,
            log_detail=reason, review_reason=reason))
        return grant

    def test_confirm_sent_records_success_no_resend(self):
        tid = self.make_task(external_task_id="EXT-R1")
        grant = self._make_needs_review(tid)
        ok = self.review.confirm_sent(tid, "已在企业微信客户端看到该消息")
        self.assertTrue(ok)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "simulated")
        self.assertIsNone(row["review_reason"])
        ex = self.repo.latest_execution(tid)
        self.assertEqual(ex["status"], "succeeded")
        logs = self.repo.list_send_logs(tid)
        self.assertEqual(logs[-1]["success"], 1)
        self.assertEqual(logs[-1]["execution_id"], grant["execution_id"])
        self.assertEqual(logs[-1]["external_task_id"], "EXT-R1")
        rlogs = self.repo.list_review_logs(tid)
        self.assertEqual(len(rlogs), 1)
        self.assertEqual(rlogs[0]["action"], ACTION_CONFIRM_SENT)
        self.assertEqual(rlogs[0]["reason"], "已在企业微信客户端看到该消息")
        self.assertTrue(rlogs[0]["created_at"])  # 时间已记录
        self.assertEqual(self.review.list_pending(), [])
        # 确认成功后绝不重发
        sender = FlakySender(fail_times=0)
        self.assertEqual(TaskScheduler(self.repo, sender=sender).run_due(
            now=NOW + timedelta(hours=1)), [])
        self.assertEqual(sender.calls, 0)

    def test_confirm_not_sent_requeues_then_executes_once(self):
        tid = self.make_task()
        self._make_needs_review(tid)
        with self.db.transaction() as c:
            c.execute("UPDATE tasks SET retry_count=2 WHERE id=?", (tid,))
        ok = self.review.confirm_not_sent(tid, "已在客户端确认无该消息")
        self.assertTrue(ok)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["retry_count"], 2)  # 保留重试计数
        self.assertIsNone(row["review_reason"])
        self.assertEqual(self.repo.latest_execution(tid)["status"], "failed")
        rlogs = self.repo.list_review_logs(tid)
        self.assertEqual(rlogs[0]["action"], ACTION_CONFIRM_NOT_SENT)
        self.assertEqual(self.repo.active_lease_count(), 0)
        # 重新入队后按正常调度执行一次
        sender = FlakySender(fail_times=0)
        outcomes = TaskScheduler(self.repo, sender=sender).run_due(now=NOW + timedelta(minutes=5))
        self.assertEqual(outcomes[0]["status"], "simulated")
        self.assertEqual(sender.calls, 1)

    def test_reason_required_both_actions(self):
        tid = self.make_task()
        self._make_needs_review(tid)
        for bad in ("", "   ", None):
            with self.assertRaises(ValueError):
                self.review.confirm_sent(tid, bad)
            with self.assertRaises(ValueError):
                self.review.confirm_not_sent(tid, bad)
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")  # 状态未被改动
        self.assertEqual(self.repo.list_review_logs(tid), [])

    def test_non_needs_review_rejected(self):
        tid = self.make_task()  # pending
        self.assertFalse(self.review.confirm_sent(tid, "原因"))
        self.assertFalse(self.review.confirm_not_sent(tid, "原因"))
        self.repo.set_status(tid, "simulated")
        self.assertFalse(self.review.confirm_sent(tid, "原因"))
        self.assertEqual(self.repo.list_review_logs(tid), [])

    def test_concurrent_review_single_winner(self):
        """两个核验操作并发：条件 UPDATE 保证只有一个成功，日志仅一条。"""
        tid = self.make_task()
        self._make_needs_review(tid)
        barrier = threading.Barrier(2)
        results, lock = [], threading.Lock()

        def worker(fn):
            repo = TaskRepository(self.db)
            review = ReviewService(repo)
            barrier.wait()
            ok = fn(review, tid, "并发核验原因")
            with lock:
                results.append(ok)

        threads = [threading.Thread(target=worker, args=(fn,)) for fn in
                   (ReviewService.confirm_sent, ReviewService.confirm_not_sent)]
        for t in threads: t.start()
        for t in threads: t.join(timeout=10)
        self.assertEqual(sorted(results), [False, True])
        self.assertIn(self.repo.get(tid)["status"], ("simulated", "pending"))
        self.assertEqual(len(self.repo.list_review_logs(tid)), 1)

    def test_list_pending_contains_execution_context(self):
        tid = self.make_task(external_task_id="EXT-R2")
        self._make_needs_review(tid)
        rows = self.review.list_pending()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], tid)
        self.assertEqual(rows[0]["external_task_id"], "EXT-R2")
        self.assertTrue(rows[0]["last_execution_at"])
        self.assertIsNotNone(rows[0]["last_execution_id"])
        ctx = self.review.get_review_context(tid)
        self.assertEqual(ctx["task"]["status"], "needs_review")
        self.assertEqual(len(ctx["executions"]), 1)
        self.assertEqual(len(ctx["send_logs"]), 1)

    def test_multi_round_review_requeue_attempt_increments(self):
        """多轮核验闭环（复审 P0-1）：确认未发送重新入队后可再次授权执行，
        执行序号独立递增不撞 UNIQUE(task_id,attempt)；确认已发送后终态不重发。"""
        tid = self.make_task(external_task_id="EXT-MR")
        sender = FlakySender(fail_times=0)
        sched = TaskScheduler(self.repo, sender=sender)
        review = ReviewService(self.repo)

        def to_review(reason):
            """把最近一次执行转入待核验（模拟超时/异常等结果不确定场景）。"""
            self.repo.set_status(tid, "needs_review")
            with self.db.transaction() as c:
                c.execute("UPDATE tasks SET review_reason=? WHERE id=?", (reason, tid))
                c.execute("""UPDATE send_executions SET status='needs_review'
                    WHERE id=(SELECT id FROM send_executions WHERE task_id=?
                              ORDER BY attempt DESC, id DESC LIMIT 1)""", (tid,))

        # 两轮：正常执行 → 结果不确定转核验 → 确认未发送 → 重新入队再执行。
        # 旧实现沿用 retry_count+1=1 会撞 UNIQUE(task_id,attempt)，任务永久无法再授权。
        for round_no in (1, 2):
            outcomes = sched.run_due(now=NOW + timedelta(minutes=round_no * 10))
            self.assertEqual(len(outcomes), 1, f"第 {round_no} 轮必须能再次授权执行")
            self.assertEqual(outcomes[0]["status"], "simulated")
            ex = self.repo.latest_execution(tid)
            self.assertEqual(ex["attempt"], round_no)  # 独立递增，不复用旧序号
            self.assertEqual(ex["idempotency_key"], f"EXT-MR#{round_no}")
            self.assertEqual(len(self.repo.list_executions(tid)), round_no)
            to_review(f"第 {round_no} 轮结果不确定，转人工核验")
            ok = review.confirm_not_sent(tid, f"第 {round_no} 轮已核实未发出")
            self.assertTrue(ok)
            self.assertEqual(self.repo.get(tid)["status"], "pending")
        # 第 3 轮：执行后确认已发送 → 终态，序号 3，之后绝不重发
        outcomes = sched.run_due(now=NOW + timedelta(minutes=30))
        self.assertEqual(outcomes[0]["status"], "simulated")
        ex3 = self.repo.latest_execution(tid)
        self.assertEqual(ex3["attempt"], 3)
        to_review("第 3 轮结果不确定")
        self.assertTrue(review.confirm_sent(tid, "已核实消息发出"))
        self.assertEqual(self.repo.get(tid)["status"], "simulated")
        self.assertEqual(self.repo.latest_execution(tid)["status"], "succeeded")
        self.assertEqual(len(self.repo.list_executions(tid)), 3)
        self.assertEqual([e["attempt"] for e in self.repo.list_executions(tid)], [1, 2, 3])
        self.assertEqual(sender.calls, 3)
        self.assertEqual(len(self.repo.list_review_logs(tid)), 3)  # 两轮确认未发送+一轮确认已发送
        self.assertEqual(sched.run_due(now=NOW + timedelta(hours=2)), [])
        self.assertEqual(sender.calls, 3)  # 确认成功后不再重发


class ConcurrentSendTests(BaseCase):
    """多线程/多进程并发调度：恰一次发送、执行记录唯一。"""

    def test_multithread_schedulers_single_send(self):
        tid = self.make_task(external_task_id="EXT-MT")
        calls, lock = [], threading.Lock()

        class CountingSender:
            def send(self, wxid, group, message):
                from taskpilot.models import SendResult
                with lock:
                    calls.append((wxid, group, message))
                time.sleep(0.05)  # 拉长发送窗口，放大竞态概率
                return SendResult(True, "[模拟发送] 并发测试成功", True)

        sender = CountingSender()
        barrier = threading.Barrier(6)
        errors = []

        def worker():
            try:
                repo = TaskRepository(self.db)
                sched = TaskScheduler(repo, sender=sender)
                barrier.wait()
                sched.run_due(now=NOW)
            except Exception as e:  # pragma: no cover
                with lock:
                    errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(6)]
        for t in threads: t.start()
        for t in threads: t.join(timeout=20)
        self.assertEqual(errors, [])
        self.assertEqual(len(calls), 1)  # 恰一次实际发送
        self.assertEqual(self.repo.get(tid)["status"], "simulated")
        self.assertEqual(len(self.repo.list_executions(tid)), 1)  # 执行记录唯一
        self.assertEqual(len(self.repo.list_send_logs(tid)), 1)
        self.assertEqual(self.repo.active_lease_count(), 0)

    def test_multiprocess_schedulers_single_execution(self):
        """两个独立 Python 进程各跑一轮完整调度：只发送一次、执行记录唯一。"""
        tid = self.make_task(external_task_id="EXT-MP")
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
            stdout, stderr = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, stderr.decode("utf-8", "replace"))
            counts.append(int(stdout.decode().strip()))
        self.assertEqual(sorted(counts), [0, 1])
        self.assertEqual(self.repo.get(tid)["status"], "simulated")
        self.assertEqual(len(self.repo.list_executions(tid)), 1)  # 跨进程幂等防重
        self.assertEqual(len(self.repo.list_send_logs(tid)), 1)
        self.assertEqual(self.repo.active_lease_count(), 0)


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：GUI 测试跳过（未验证）")
class ReviewGuiTests(GuiBase):
    """核验界面离屏测试：8 列信息、二次确认、原因必填、执行日志查看。

    offscreen 驱动真实 PySide6 控件；QMessageBox/QInputDialog 以桩替换防模态阻塞。
    真实桌面交互（鼠标点击/渲染/DPI）不在本测试范围，测试报告单独标注。
    """

    def _make_needs_review(self, tid, reason="执行超时，结果不确定"):
        token = self.repo.claim_task(tid, fmt(NOW))
        auth = SendAuthorizationService(self.db)
        ok, _, grant = auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok)
        auth.mark_sending(grant["execution_id"])
        self.assertTrue(self.repo.recover_stale_task(
            tid, token, "needs_review", last_error=reason, retry_increment=False,
            log_detail=reason, review_reason=reason))
        return grant

    def test_review_dialog_eight_columns_and_content(self):
        tid = self.make_task(external_task_id="GUI-R1", group_name="核验群")
        self._make_needs_review(tid)
        dlg = ReviewDialog(self.win, self.repo)
        try:
            self.assertEqual(dlg.table.columnCount(), 8)
            headers = [dlg.table.horizontalHeaderItem(j).text() for j in range(8)]
            self.assertEqual(headers, ["任务ID", "外部任务ID", "节点wxid", "群名称", "计划发送时间",
                                       "最近执行时间", "最后错误/不确定原因", "核验状态"])
            self.assertEqual(dlg.table.rowCount(), 1)
            self.assertEqual(dlg.table.item(0, 0).text(), str(tid))
            self.assertEqual(dlg.table.item(0, 1).text(), "GUI-R1")
            self.assertEqual(dlg.table.item(0, 2).text(), self.NODE_WXID)
            self.assertEqual(dlg.table.item(0, 3).text(), "核验群")
            self.assertNotEqual(dlg.table.item(0, 5).text(), "-")  # 最近执行时间已填充
            self.assertIn("不确定", dlg.table.item(0, 6).text())
            self.assertEqual(dlg.table.item(0, 7).text(), "待人工核验")
        finally:
            dlg.deleteLater(); pump(0.02)

    def test_confirm_sent_second_confirmation_no_keeps_state(self):
        tid = self.make_task()
        self._make_needs_review(tid)
        dlg = ReviewDialog(self.win, self.repo)
        try:
            dlg.table.selectRow(0)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as q, \
                 patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
                dlg.confirm_sent()
            self.assertEqual(q.call_count, 1)  # 确有二次确认
            self.assertEqual(self.repo.get(tid)["status"], "needs_review")  # 拒绝后状态不变
            self.assertEqual(self.repo.list_review_logs(tid), [])
        finally:
            dlg.deleteLater(); pump(0.02)

    def test_confirm_sent_with_reason_writes_log(self):
        tid = self.make_task()
        self._make_needs_review(tid)
        dlg = ReviewDialog(self.win, self.repo)
        try:
            dlg.table.selectRow(0)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
                 patch.object(QInputDialog, "getText", return_value=("已在客户端核实消息已发出", True)), \
                 patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
                dlg.confirm_sent()
            self.assertEqual(self.repo.get(tid)["status"], "simulated")
            rlogs = self.repo.list_review_logs(tid)
            self.assertEqual(len(rlogs), 1)
            self.assertEqual(rlogs[0]["reason"], "已在客户端核实消息已发出")
            self.assertEqual(dlg.table.rowCount(), 0)  # 刷新后不再显示
        finally:
            dlg.deleteLater(); pump(0.02)

    def test_confirm_not_sent_empty_reason_blocked(self):
        tid = self.make_task()
        self._make_needs_review(tid)
        dlg = ReviewDialog(self.win, self.repo)
        try:
            dlg.table.selectRow(0)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
                 patch.object(QInputDialog, "getText", return_value=("   ", True)), \
                 patch.object(QMessageBox, "information"), \
                 patch.object(QMessageBox, "warning") as warn:
                dlg.confirm_not_sent()
            self.assertEqual(warn.call_count, 1)  # 空原因被拦截并提示
            self.assertEqual(self.repo.get(tid)["status"], "needs_review")
            self.assertEqual(self.repo.list_review_logs(tid), [])
        finally:
            dlg.deleteLater(); pump(0.02)

    def test_confirm_not_sent_requeues(self):
        tid = self.make_task()
        self._make_needs_review(tid)
        dlg = ReviewDialog(self.win, self.repo)
        try:
            dlg.table.selectRow(0)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
                 patch.object(QInputDialog, "getText", return_value=("已确认客户端无该消息", True)), \
                 patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
                dlg.confirm_not_sent()
            self.assertEqual(self.repo.get(tid)["status"], "pending")
            self.assertEqual(self.repo.list_review_logs(tid)[0]["action"], "confirm_not_sent")
        finally:
            dlg.deleteLater(); pump(0.02)

    def test_execution_log_dialog_tables(self):
        tid = self.make_task(external_task_id="GUI-R2")
        self._make_needs_review(tid)
        ReviewService(self.repo).confirm_sent(tid, "核实已发送")
        dlg = ExecutionLogDialog(self.win, self.repo, tid)
        try:
            tables = dlg.findChildren(QTableWidget)
            self.assertEqual(len(tables), 2)
            exec_table = next(t for t in tables if t.columnCount() == 9)
            review_table = next(t for t in tables if t.columnCount() == 5)
            self.assertEqual(exec_table.columnCount(), 9)
            self.assertEqual(exec_table.rowCount(), 1)
            self.assertEqual(exec_table.item(0, 2).text(), "GUI-R2")
            self.assertEqual(exec_table.item(0, 6).text(), "已成功")
            self.assertEqual(review_table.columnCount(), 5)
            self.assertEqual(review_table.rowCount(), 1)
            self.assertEqual(review_table.item(0, 1).text(), "确认已发送")
        finally:
            dlg.deleteLater(); pump(0.02)

    def test_main_window_review_entry(self):
        buttons = [b.text() for b in self.win.findChildren(QPushButton)]
        self.assertIn("待核验任务", buttons)
        tid = self.make_task()
        self._make_needs_review(tid)
        with patch.object(ReviewDialog, "exec", return_value=0) as ex:
            self.win.open_review()
        self.assertEqual(ex.call_count, 1)  # 入口打开核验对话框并刷新


if __name__ == "__main__":
    unittest.main()
