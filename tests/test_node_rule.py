"""0.1.4 单机单节点 wxid 规则测试（T01-T18 + 并发/迁移/安全专项）。

全部真实调用服务与 repository（非独立字符串比较函数）。
分节：迁移与节点服务 / 同步过滤 / 任务服务 / 调度 / 发送守卫 / 节点修改安全 / 并发与多进程。
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from taskpilot.database import Database, SCHEMA
from taskpilot.migrations import (SCHEMA_VERSION, NODE_CONFIG_KEY, NODE_CHANGE_LOG_KEY,
                                  apply_migrations, get_user_version)
from taskpilot.models import Task
from taskpilot.repository import TaskRepository
from taskpilot.services.account_service import AccountRepository, AccountService
from taskpilot.services.node_service import NodeService, normalize_wxid
from taskpilot.services.settings_service import SettingsService
from taskpilot.services.task_service import TaskService
from taskpilot.services.sync_service import SyncService, MockTaskAdapter
from taskpilot.services.scheduler import TaskScheduler, SCHEDULED_AT_FORMAT
from taskpilot.services.sender import MockWeComSender

PAST = (datetime.now() - timedelta(hours=1)).strftime(SCHEDULED_AT_FORMAT)
FUTURE = (datetime.now() + timedelta(hours=1)).strftime(SCHEDULED_AT_FORMAT)
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def make_db(tmp):
    return Database(Path(tmp) / "node_test.db")


def make_task(wxid="wxid_001", ext=None, scheduled_at=PAST, status="pending"):
    return Task(external_task_id=ext, wxid=wxid, group_name="测试群", message="内容",
                scheduled_at=scheduled_at, status=status, source="manual")


class NodeBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = make_db(self._tmp.name)
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.accounts = AccountService(AccountRepository(self.db))
        self.settings = SettingsService(self.repo)
        self.settings.ensure_app_defaults()

    def tearDown(self):
        self._tmp.cleanup()

    def configure(self, wxid="wxid_001"):
        return self.node.configure(wxid)


# ================= 迁移与节点配置（P0-01 / P0-02 / T02 T03 T14 T15 T16） =================

class MigrationV3(NodeBase):
    def _legacy_v2_db(self, accounts):
        """构造 v2 旧库（含历史任务/日志/账号），返回路径。"""
        path = Path(self._tmp.name) / "legacy.db"
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)
        conn.execute("PRAGMA user_version = 2")
        conn.execute("INSERT INTO tasks(external_task_id,wxid,group_name,message,scheduled_at,status,source)"
                     " VALUES('HIST-1','wx_old','历史群','历史消息','2026-01-01T00:00:00','simulated','api')")
        conn.execute("INSERT INTO send_logs(task_id,success,detail,simulated,attempt) VALUES(1,1,'历史发送',1,1)")
        conn.execute("INSERT INTO app_settings(key,value) VALUES('sync_interval_seconds','45')")
        for wxid, name in accounts:
            conn.execute("INSERT INTO wx_accounts(wxid,display_name,note) VALUES(?,?,?)",
                         (wxid, name, "历史备注"))
        conn.commit()
        conn.close()
        return path

    def test_fresh_db_unconfigured(self):
        """全新库：节点未配置（空库补播），禁止执行前态。"""
        node = self.node.get_node()
        self.assertEqual(node["state"], "unconfigured")
        self.assertEqual(node["wxid"], "")
        self.assertFalse(self.node.is_active())
        conn = self.db.connect()
        try:
            self.assertEqual(get_user_version(conn), SCHEMA_VERSION)
        finally:
            conn.close()

    def test_T14_single_account_migrated(self):
        """T14 历史仅一个账号：安全迁移为节点，信息保留，历史任务/日志零丢失，日志可追踪。"""
        path = self._legacy_v2_db([("wx_legacy", "历史名称")])
        db = Database(path)
        node = NodeService(db).get_node()
        self.assertEqual(node["state"], "configured")
        self.assertEqual(node["wxid"], "wx_legacy")
        repo = TaskRepository(db)
        self.assertEqual(len(repo.list_all()), 1)          # 历史任务保留
        self.assertEqual(len(repo.list_send_logs()), 1)    # 历史日志保留
        acc = AccountRepository(db).find_by_wxid("wx_legacy")
        self.assertEqual(acc["display_name"], "历史名称")
        self.assertEqual(acc["note"], "历史备注")
        self.assertEqual(repo.get_setting("sync_interval_seconds"), "45")  # 设置保留
        log = NodeService(db).change_log()
        self.assertTrue(any(e["operation"] == "升级迁移 v2→v3" and e["to_wxid"] == "wx_legacy" for e in log))

    def test_T15_multi_accounts_pending(self):
        """T15 历史多账号：待确认、不擅自选择、不删除、暂停执行；选定后恢复。"""
        path = self._legacy_v2_db([("wx_a", "A"), ("wx_b", "B"), ("wx_c", "C")])
        db = Database(path)
        ns = NodeService(db)
        node = ns.get_node()
        self.assertEqual(node["state"], "pending_confirm")
        self.assertEqual(node["wxid"], "")
        self.assertFalse(ns.is_active())
        accs = AccountRepository(db).list_all()
        self.assertEqual(len(accs), 3)  # 一条不删
        # 待确认期间禁止配置/修改/启停
        with self.assertRaises(ValueError):
            ns.configure("wx_new")
        with self.assertRaises(ValueError):
            ns.change_node("wx_new")
        with self.assertRaises(ValueError):
            ns.set_account_enabled(accs[0]["id"], False)
        # 用户明确选定 → 恢复执行，其余停用保留
        ns.confirm_pending(accs[1]["id"])
        node = ns.get_node()
        self.assertEqual(node["state"], "configured")
        self.assertEqual(node["wxid"], "wx_b")
        self.assertTrue(ns.is_active())
        accs = AccountRepository(db).list_all()
        self.assertEqual(len(accs), 3)
        self.assertEqual([a["enabled"] for a in accs], [0, 1, 0])
        self.assertTrue(any(e["operation"] == "待确认选定节点" for e in ns.change_log()))

    def test_zero_accounts_unconfigured(self):
        """情况 A：历史库无账号 → 未配置，提示配置前禁止执行。"""
        path = self._legacy_v2_db([])
        db = Database(path)
        ns = NodeService(db)
        self.assertEqual(ns.get_node()["state"], "unconfigured")
        ok, reason = ns.validate_task_wxid("wx_any")
        self.assertFalse(ok)
        self.assertIn("未配置", reason)

    def test_migration_idempotent_reopen(self):
        """重复打开不重复迁移、不覆盖用户后来的配置。"""
        path = self._legacy_v2_db([("wx_legacy", "L")])
        db = Database(path)
        NodeService(db).change_node("wx_changed")
        db2 = Database(path)  # 再次打开
        node = NodeService(db2).get_node()
        self.assertEqual(node["wxid"], "wx_changed")
        self.assertEqual(node["state"], "configured")
        log = NodeService(db2).change_log()
        self.assertEqual(sum(1 for e in log if e["operation"] == "升级迁移 v2→v3"), 1)

    def test_migration_failure_rolls_back(self):
        """迁移失败回滚：触发器注入 app_settings 写入失败 → 版本与数据全部回滚。"""
        path = self._legacy_v2_db([("wx_legacy", "L")])
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TRIGGER fail_node BEFORE INSERT ON app_settings "
                     "BEGIN SELECT RAISE(ABORT,'注入故障'); END")
        conn.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            with conn:
                apply_migrations(conn, SCHEMA)
        conn.close()
        # 重新打开验证：版本仍 2、无 node_config、历史数据完整
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        self.assertEqual(get_user_version(conn), 2)
        self.assertIsNone(conn.execute("SELECT value FROM app_settings WHERE key=?",
                                       (NODE_CONFIG_KEY,)).fetchone())
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM send_logs").fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM wx_accounts").fetchone()[0], 1)
        conn.execute("DROP TRIGGER fail_node")
        conn.commit()
        conn.close()
        # 故障解除后正常升级
        db = Database(path)
        self.assertEqual(NodeService(db).get_node()["wxid"], "wx_legacy")

    def test_v0_legacy_chain_to_current(self):
        """v0 旧库（0.1.0）逐级迁移到当前版本（0.1.5=v4），数据保留、节点未配置。

        0.1.5 适配（豁免表 A 类）：原 test_v0_legacy_chain_to_v3 断言终点版本 3；
        v4 引入后迁移链终点为 SCHEMA_VERSION，测试意图（逐级不跳级、零丢失）不变。"""
        path = Path(self._tmp.name) / "v0.db"
        conn = sqlite3.connect(path)
        conn.executescript("""CREATE TABLE tasks(id INTEGER PRIMARY KEY AUTOINCREMENT,
            external_task_id TEXT UNIQUE, wxid TEXT NOT NULL DEFAULT '', group_name TEXT NOT NULL,
            message TEXT NOT NULL, scheduled_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE send_logs(id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER,
            success INTEGER NOT NULL, detail TEXT NOT NULL, simulated INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE app_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);""")
        conn.execute("INSERT INTO tasks(external_task_id,wxid,group_name,message,scheduled_at)"
                     " VALUES('V0-1','','旧群','旧消息','2026-01-01T00:00:00')")
        conn.commit()
        conn.close()
        db = Database(path)
        conn = db.connect()
        try:
            self.assertEqual(get_user_version(conn), SCHEMA_VERSION)
            for table in ("send_executions", "send_leases", "review_logs"):
                self.assertIsNotNone(conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                    (table,)).fetchone())
        finally:
            conn.close()
        self.assertEqual(len(TaskRepository(db).list_all()), 1)
        self.assertEqual(NodeService(db).get_node()["state"], "unconfigured")


class NodeConfig(NodeBase):
    def test_T02_configure_success(self):
        """T02 配置 wxid_001 成功，持久化（T16 重启仍有效）。"""
        node = self.configure("wxid_001")
        self.assertEqual(node["state"], "configured")
        self.assertEqual(node["wxid"], "wxid_001")
        self.assertTrue(self.node.is_active())
        # T16：重新打开数据库（模拟重启）配置仍在
        db2 = Database(self.db.path)
        self.assertEqual(NodeService(db2).get_node()["wxid"], "wxid_001")

    def test_T03_second_node_rejected(self):
        """T03 已配置后再添加 wxid_002 拒绝（单节点约束，服务层）。"""
        self.configure("wxid_001")
        with self.assertRaises(ValueError) as ctx:
            self.node.configure("wxid_002")
        self.assertIn("只允许一个节点", str(ctx.exception))
        self.assertEqual(self.node.get_node()["wxid"], "wxid_001")
        self.assertEqual(len(AccountRepository(self.db).list_all()), 1)

    def test_configure_strips_and_rejects_empty(self):
        """节点 wxid 去首尾空格；空/纯空格拒绝。"""
        node = self.configure("  wxid_001  ")
        self.assertEqual(node["wxid"], "wxid_001")
        db2 = make_db(tempfile.mkdtemp(dir=self._tmp.name))
        ns2 = NodeService(db2)
        for bad in ("", "   ", None):
            with self.assertRaises(ValueError):
                ns2.configure(bad)

    def test_change_node_requires_configured(self):
        with self.assertRaises(ValueError):
            self.node.change_node("wx_x")

    def test_node_cannot_be_disabled(self):
        """禁止停用当前节点（防隐式停摆）；非节点档案可启停。"""
        self.configure("wxid_001")
        acc = AccountRepository(self.db).find_by_wxid("wxid_001")
        with self.assertRaises(ValueError) as ctx:
            self.node.set_account_enabled(acc["id"], False)
        self.assertIn("不能停用当前节点", str(ctx.exception))
        # 历史档案（非节点）可启停
        self.accounts.add("wx_archive")
        arch = AccountRepository(self.db).find_by_wxid("wx_archive")
        self.node.set_account_enabled(arch["id"], False)
        self.assertFalse(AccountRepository(self.db).get(arch["id"])["enabled"])

    def test_change_log_records_before_after(self):
        """变更日志含前后 wxid/时间/操作/结果，无凭据字段。"""
        self.configure("wx_old")
        self.node.change_node("wx_new")
        log = self.node.change_log()
        change = [e for e in log if e["operation"] == "修改节点"]
        self.assertEqual(len(change), 1)
        self.assertEqual(change[0]["from_wxid"], "wx_old")
        self.assertEqual(change[0]["to_wxid"], "wx_new")
        self.assertTrue(change[0]["time"])
        self.assertEqual(change[0]["result"], "configured")

    def test_concurrent_configure_only_one_wins(self):
        """多线程并发配置：仅一个成功，其余明确拒绝，最终单节点。"""
        results, errors = [], []
        barrier = threading.Barrier(8)

        def worker(i):
            try:
                barrier.wait(timeout=10)
                ns = NodeService(self.db)
                ns.configure(f"wx_race_{i}")
                results.append(i)
            except Exception as e:  # noqa: BLE001 - 收集传回主线程
                errors.append((i, type(e).__name__, str(e)))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)
        self.assertTrue(all(not t.is_alive() for t in threads))
        self.assertEqual(len(results), 1, f"应恰一个成功：{results} errors={errors}")
        self.assertEqual(len(errors), 7)
        self.assertTrue(all(kind == "ValueError" for _, kind, _ in errors))
        node = self.node.get_node()
        self.assertEqual(node["state"], "configured")
        self.assertEqual(node["wxid"], f"wx_race_{results[0]}")
        self.assertEqual(len(AccountRepository(self.db).list_all()), 1)


# ================= 同步过滤（P0-03 / T04-T07 + 并发同步） =================

class SyncFilter(NodeBase):
    def setUp(self):
        super().setUp()
        self.sync = SyncService(self.repo)

    def _item(self, wxid, ext="EXT-1"):
        return {"external_task_id": ext, "wxid": wxid, "group_name": "群",
                "message": "消息", "scheduled_at": PAST}

    def test_T04_matching_imported(self):
        self.configure("wxid_001")
        r = self.sync.import_tasks([self._item("wxid_001")], detailed=True)
        self.assertEqual(r["inserted"], 1)
        self.assertEqual(r["skipped_wxid_mismatch"], 0)
        self.assertEqual(len(self.repo.list_all()), 1)

    def test_T05_mismatch_rejected(self):
        self.configure("wxid_001")
        r = self.sync.import_tasks([self._item("wxid_002")], detailed=True)
        self.assertEqual(r["inserted"], 0)
        self.assertEqual(r["skipped_wxid_mismatch"], 1)
        self.assertEqual(len(self.repo.list_all()), 0)

    def test_T06_T07_empty_null_spaces_rejected(self):
        self.configure("wxid_001")
        items = [self._item("", "E1"), self._item(None, "E2"), self._item("   ", "E3")]
        r = self.sync.import_tasks(items, detailed=True)
        self.assertEqual(r["inserted"], 0)
        self.assertEqual(r["skipped_wxid_empty"], 3)
        self.assertEqual(len(self.repo.list_all()), 0)

    def test_missing_wxid_key_rejected(self):
        self.configure("wxid_001")
        item = self._item("wxid_001")
        del item["wxid"]
        r = self.sync.import_tasks([item], detailed=True)
        self.assertEqual(r["inserted"], 0)
        self.assertEqual(r["skipped_wxid_empty"], 1)

    def test_exact_match_no_case_folding(self):
        """精确匹配：大小写/包含/前后空格差异不得放行（任务侧 strip 后仍须全等）。"""
        self.configure("wxid_001")
        items = [self._item("WXID_001", "E1"), self._item("wxid_001_extra", "E2"),
                 self._item("wxid_00", "E3")]
        r = self.sync.import_tasks(items, detailed=True)
        self.assertEqual(r["inserted"], 0)
        self.assertEqual(r["skipped_wxid_mismatch"], 3)

    def test_unconfigured_blocks_import(self):
        """未配置节点：不允许导入可执行任务（全部拒绝，明确统计）。"""
        r = self.sync.import_tasks([self._item("wxid_001")], detailed=True)
        self.assertEqual(r["inserted"], 0)
        self.assertEqual(r["skipped"], 1)
        self.assertTrue(any("未配置" in e["reason"] for e in r["errors"]))
        self.assertEqual(len(self.repo.list_all()), 0)

    def test_pending_confirm_blocks_import(self):
        self.accounts.add("wx_a")
        self.accounts.add("wx_b")
        db2 = Database(self.db.path)  # 触发多账号→待确认需重新迁移；直接构造状态
        # 直接置待确认状态（模拟迁移结果）
        self.repo.set_setting(NODE_CONFIG_KEY, json.dumps(
            {"wxid": "", "state": "pending_confirm", "configured_at": None}))
        r = self.sync.import_tasks([self._item("wx_a")], detailed=True)
        self.assertEqual(r["inserted"], 0)
        self.assertTrue(any("待确认" in e["reason"] for e in r["errors"]))

    def test_stats_legacy_fields_compat(self):
        """保留 inserted/skipped 兼容字段；新统计不匹配/空值独立计数。"""
        self.configure("wxid_001")
        items = [self._item("wxid_001", "E1"), self._item("wxid_001", "E1"),  # 重复
                 self._item("wxid_002", "E2"), self._item("", "E3")]
        r = self.sync.import_tasks(items)
        self.assertEqual(r["inserted"], 1)
        self.assertEqual(r["skipped"], 3)  # 重复1+不匹配1+空1（兼容口径合计）
        self.assertEqual(r["skipped_wxid_mismatch"], 1)
        self.assertEqual(r["skipped_wxid_empty"], 1)

    def test_format_error_kind_preserved(self):
        """时间格式错误仍计 failed/kind=format（wxid 校验在时间校验之后）。"""
        self.configure("wxid_001")
        item = self._item("wxid_002")
        item["scheduled_at"] = "不是时间"
        r = self.sync.import_tasks([item], detailed=True)
        self.assertEqual(r["failed"], 1)
        self.assertEqual(r["errors"][0]["kind"], "format")

    def test_concurrent_sync_filter(self):
        """并发同步过滤：8 线程混合匹配/不匹配/空 wxid，仅匹配任务入库且无异常。"""
        self.configure("wxid_001")
        errors = []
        barrier = threading.Barrier(8)

        def worker(i):
            try:
                barrier.wait(timeout=10)
                sync = SyncService(self.repo)
                wxid = "wxid_001" if i % 2 == 0 else "wxid_002"
                sync.import_tasks([self._item(wxid, f"C-{i}")], detailed=True)
            except Exception as e:  # noqa: BLE001
                errors.append((i, repr(e)))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=20)
        self.assertTrue(all(not t.is_alive() for t in threads))
        self.assertEqual(errors, [])
        tasks = self.repo.list_all()
        self.assertEqual(len(tasks), 4)  # 仅偶数线程的匹配任务
        self.assertTrue(all(t["wxid"] == "wxid_001" for t in tasks))


# ================= 任务服务层（P0-04 / T08 T17） =================

class TaskServiceGuard(NodeBase):
    def setUp(self):
        super().setUp()
        self.service = TaskService(self.repo)

    def test_T08_manual_mismatch_rejected(self):
        self.configure("wxid_001")
        with self.assertRaises(ValueError) as ctx:
            self.service.add(make_task(wxid="wxid_002"))
        self.assertIn("不一致", str(ctx.exception))
        self.assertEqual(len(self.repo.list_all()), 0)

    def test_manual_empty_rejected(self):
        self.configure("wxid_001")
        for bad in ("", "   ", None):
            with self.assertRaises(ValueError):
                self.service.add(make_task(wxid=bad))
        self.assertEqual(len(self.repo.list_all()), 0)

    def test_manual_unconfigured_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            self.service.add(make_task(wxid="wxid_001"))
        self.assertIn("未配置", str(ctx.exception))

    def test_manual_matching_allowed(self):
        self.configure("wxid_001")
        tid = self.service.add(make_task(wxid="wxid_001"))
        self.assertIsNotNone(tid)

    def test_T17_other_entry_cannot_bypass(self):
        """T17 通过 update 入口把任务改成不匹配 wxid 同样被拒。"""
        self.configure("wxid_001")
        tid = self.service.add(make_task(wxid="wxid_001"))
        row = self.repo.get(tid)
        t = Task(id=tid, external_task_id=row["external_task_id"], wxid="wxid_002",
                 group_name=row["group_name"], message=row["message"],
                 scheduled_at=row["scheduled_at"], status=row["status"], source=row["source"])
        with self.assertRaises(ValueError):
            self.service.update(t)
        self.assertEqual(self.repo.get(tid)["wxid"], "wxid_001")

    def test_update_sending_check_first(self):
        """sending 保护优先于 wxid 校验（0.1.3 文案保留）。"""
        self.configure("wxid_001")
        tid = self.repo.create(make_task(wxid="wxid_001"))
        self.repo.claim_task(tid, datetime.now().strftime(SCHEDULED_AT_FORMAT))
        row = self.repo.get(tid)
        t = Task(id=tid, external_task_id=row["external_task_id"], wxid="wxid_002",
                 group_name="改", message="改", scheduled_at=row["scheduled_at"],
                 status=row["status"], source=row["source"])
        with self.assertRaises(ValueError) as ctx:
            self.service.update(t)
        self.assertIn("正在执行中", str(ctx.exception))


# ================= 调度校验（P0-05 / T01 T09-T12） =================

class SchedulerGuard(NodeBase):
    def setUp(self):
        super().setUp()
        self.sender = MockWeComSender()
        self.sched = TaskScheduler(self.repo, sender=self.sender, settings=self.settings)

    def _seed(self, wxid):
        return self.repo.create(make_task(wxid=wxid))

    def test_T01_unconfigured_no_execution(self):
        """T01 未配置节点：调度不执行任何任务、不调用 sender。"""
        tid = self._seed("wxid_001")
        outcomes = self.sched.run_due()
        self.assertEqual(outcomes, [])
        self.assertEqual(len(self.sender.calls), 0)
        self.assertEqual(self.repo.get(tid)["status"], "pending")

    def test_T09_matching_executes(self):
        self.configure("wxid_001")
        self._seed("wxid_001")
        outcomes = self.sched.run_due()
        self.assertEqual(len(outcomes), 1)
        self.assertTrue(outcomes[0]["success"])
        self.assertEqual(len(self.sender.calls), 1)

    def test_T10_mismatch_no_send(self):
        """T10 不匹配任务：不调用 sender.send，intercepted 终态记明确原因，不循环。"""
        self.configure("wxid_001")
        tid = self._seed("wxid_002")
        outcomes = self.sched.run_due()
        self.assertEqual(len(self.sender.calls), 0)
        self.assertEqual(outcomes[0]["status"], "intercepted")
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "intercepted")
        self.assertIn("不一致", row["last_error"])
        # 30 天后再扫描：零执行（不无限循环）
        later = datetime.now() + timedelta(days=30)
        self.assertEqual(self.sched.run_due(now=later), [])
        self.assertEqual(len(self.sender.calls), 0)

    def test_T11_empty_wxid_no_send(self):
        """T11 空 wxid 任务：不调用 sender（0.1.3 兼容放行已废除）。"""
        self.configure("wxid_001")
        for i, bad in enumerate(("", "   ")):
            tid = self._seed(bad)
            outcomes = self.sched.run_due()
            self.assertEqual(len(self.sender.calls), 0)
            self.assertEqual(self.repo.get(tid)["status"], "intercepted")
            self.assertIn("为空", self.repo.get(tid)["last_error"])

    def test_T12_unconfigured_scheduler_gate(self):
        """T12 未配置节点启动调度：入口门控返回空，不认领不发送。"""
        tid = self._seed("wxid_001")
        self.assertEqual(self.sched.run_due(), [])
        self.assertEqual(self.repo.get(tid)["status"], "pending")
        self.assertIsNone(self.repo.get(tid)["claimed_at"])

    def test_pending_confirm_gate(self):
        self.repo.set_setting(NODE_CONFIG_KEY, json.dumps(
            {"wxid": "", "state": "pending_confirm", "configured_at": None}))
        tid = self._seed("wx_a")
        self.assertEqual(self.sched.run_due(), [])
        self.assertEqual(self.repo.get(tid)["status"], "pending")

    def test_node_changed_mid_flight_recheck(self):
        """认领后节点被改：send 前再验拒绝，不发送、failed 终态。"""
        self.configure("wxid_001")
        tid = self._seed("wxid_001")
        orig_claim = self.repo.claim_task

        def claim_then_change(task_id, now_str):
            token = orig_claim(task_id, now_str)
            if token:
                self.node.change_node("wxid_999")
            return token

        self.repo.claim_task = claim_then_change
        outcomes = self.sched.run_due()
        self.assertEqual(len(self.sender.calls), 0)
        self.assertEqual(outcomes[0]["status"], "intercepted")
        self.assertIn("不一致", self.repo.get(tid)["last_error"])


# ================= 发送守卫（P0-06 / T18） =================

class GuardedSenderTest(NodeBase):
    def test_T18_direct_send_cannot_bypass(self):
        """T18 直接调用发送服务（GuardedSender）仍不能绕过节点校验。"""
        from taskpilot.services.sender import GuardedSender
        self.configure("wxid_001")
        inner = MockWeComSender()
        guarded = GuardedSender(inner, self.node)
        # 匹配：放行
        r = guarded.send("wxid_001", "群", "消息")
        self.assertTrue(r.success)
        self.assertEqual(len(inner.calls), 1)
        # 不匹配/空/未配置：拒绝且不触达内层
        for bad in ("wxid_002", "", "   ", None):
            r = guarded.send(bad, "群", "消息")
            self.assertFalse(r.success)
            self.assertFalse(r.retryable)  # 拒绝不得进重试循环
            self.assertTrue(r.detail)
        self.assertEqual(len(inner.calls), 1)

    def test_guarded_unconfigured_rejects(self):
        from taskpilot.services.sender import GuardedSender
        inner = MockWeComSender()
        guarded = GuardedSender(inner, self.node)
        r = guarded.send("wxid_001", "群", "消息")
        self.assertFalse(r.success)
        self.assertIn("未配置", r.detail)
        self.assertEqual(len(inner.calls), 0)

    def test_scheduler_default_uses_guarded(self):
        """生产组装：TaskScheduler 默认 sender 为 GuardedSender（最后一道保护）。"""
        from taskpilot.services.sender import GuardedSender
        sched = TaskScheduler(self.repo, settings=self.settings)
        self.assertIsInstance(sched.sender, GuardedSender)


# ================= 节点修改任务安全（P0-08 / T13 + sending 并发） =================

class NodeChangeSafety(NodeBase):
    def test_T13_revalidate_after_change(self):
        """T13 修改节点后旧任务重新校验：不匹配停止、匹配保留、历史不动、不删除。"""
        self.configure("wx_old")
        t_match = self.repo.create(make_task(wxid="wx_new", ext="M"))   # 与新节点匹配
        t_old = self.repo.create(make_task(wxid="wx_old", ext="O"))     # 旧节点任务
        t_empty = self.repo.create(make_task(wxid="", ext="E"))
        t_done = self.repo.create(make_task(wxid="wx_old", ext="D", status="simulated"))
        self.repo.add_send_log(t_done, True, "历史发送")
        result = self.node.change_node("wx_new")
        self.assertEqual(result["swept"], 2)  # t_old + t_empty
        self.assertEqual(self.repo.get(t_match)["status"], "pending")
        self.assertEqual(self.repo.get(t_old)["status"], "failed")
        self.assertIn("节点已变更", self.repo.get(t_old)["last_error"])
        self.assertEqual(self.repo.get(t_empty)["status"], "failed")
        self.assertEqual(self.repo.get(t_done)["status"], "simulated")  # 已完成保持
        self.assertEqual(len(self.repo.list_all()), 4)                  # 不删除
        self.assertEqual(len(self.repo.list_send_logs()), 1)            # 日志不删
        # 修改后调度：仅新节点匹配任务可执行
        sched = TaskScheduler(self.repo, settings=self.settings)
        outcomes = sched.run_due()
        self.assertEqual([o["task_id"] for o in outcomes], [t_match])

    def test_sending_not_touched_by_sweep(self):
        """节点修改清扫绝不改写 sending 任务（原并发保护）。"""
        self.configure("wx_old")
        tid = self.repo.create(make_task(wxid="wx_old"))
        token = self.repo.claim_task(tid, datetime.now().strftime(SCHEDULED_AT_FORMAT))
        self.assertIsNotNone(token)
        self.node.change_node("wx_new")
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "sending")
        self.assertEqual(row["claimed_at"], token)
        # 原执行流程仍可凭据终态（状态机未被破坏）
        ok = self.repo.finalize_task(tid, token, "simulated", success=True, detail="完成", attempt=1)
        self.assertTrue(ok)

    def test_sweep_concurrent_with_claim(self):
        """清扫与认领并发：条件 UPDATE 原子，sending 不被误改，无异常。"""
        self.configure("wx_old")
        ids = [self.repo.create(make_task(wxid="wx_old", ext=f"S-{i}")) for i in range(20)]
        errors = []
        barrier = threading.Barrier(3)

        def sweeper():
            try:
                barrier.wait(timeout=10)
                self.node.change_node("wx_new")
            except Exception as e:  # noqa: BLE001
                errors.append(("sweep", repr(e)))

        def claimer(k):
            try:
                barrier.wait(timeout=10)
                now = datetime.now().strftime(SCHEDULED_AT_FORMAT)
                for tid in ids:
                    token = self.repo.claim_task(tid, now)
                    if token:
                        self.repo.finalize_task(tid, token, "simulated", success=True,
                                                detail="并发完成", attempt=1)
            except Exception as e:  # noqa: BLE001
                errors.append((k, repr(e)))

        threads = [threading.Thread(target=sweeper),
                   threading.Thread(target=claimer, args=(1,)),
                   threading.Thread(target=claimer, args=(2,))]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=20)
        self.assertTrue(all(not t.is_alive() for t in threads))
        self.assertEqual(errors, [])
        for tid in ids:
            row = self.repo.get(tid)
            self.assertIn(row["status"], ("failed", "simulated"))  # 无 sending 残留、无异常态
            if row["status"] == "failed":
                self.assertIn("节点已变更", row["last_error"])
        self.assertEqual(self.node.get_node()["wxid"], "wx_new")


# ================= 多进程回归（保留 0.1.3 机制） =================

class MultiProcessRegression(NodeBase):
    def test_two_processes_claim_regression(self):
        """多进程认领回归：节点规则不影响数据层原子认领（_claim_worker 原样）。"""
        self.configure("wxid_001")
        tid = self.repo.create(make_task(wxid="wxid_001"))
        now = datetime.now().strftime(SCHEDULED_AT_FORMAT)
        ready_dir = Path(self._tmp.name) / "ready"
        ready_dir.mkdir()
        procs, outs = [], []
        worker = str(PROJECT_ROOT / "tests" / "_claim_worker.py")
        for i in range(2):
            out = str(Path(self._tmp.name) / f"out_{i}.txt")
            outs.append(out)
            procs.append(subprocess.Popen(
                [sys.executable, "-X", "utf8", worker, str(self.db.path), str(tid),
                 now, str(ready_dir), str(i), out],
                cwd=str(PROJECT_ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE))
        for p in procs:
            p.wait(timeout=30)
        self.assertTrue(all(p.returncode == 0 for p in procs),
                        [p.stderr.read().decode("utf-8", "replace") for p in procs])
        tokens = [Path(o).read_text(encoding="utf-8").strip() for o in outs]
        winners = [t for t in tokens if t and t != "NONE"]
        self.assertEqual(len(winners), 1)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "sending")
        self.assertEqual(row["claimed_at"], winners[0])
        self.assertEqual(len(self.repo.list_send_logs()), 0)


if __name__ == "__main__":
    unittest.main()