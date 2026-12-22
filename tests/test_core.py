import sqlite3
import tempfile, unittest
from datetime import datetime, timedelta
from pathlib import Path
from taskpilot.database import Database
from taskpilot.migrations import SCHEMA_VERSION, SchemaVersionError, get_user_version
from taskpilot.repository import TaskRepository
from taskpilot.models import Task
from taskpilot.services.sync_service import (SyncService, MockTaskAdapter, SyncError, SyncErrorKind,
                                             normalize_scheduled_at)
from taskpilot.services.settings_service import SettingsService, clamp_sync_interval
from taskpilot.services.node_service import NodeService
from taskpilot.services.sender import MockWeComSender
from taskpilot.services.scheduler import TaskScheduler, SCHEDULED_AT_FORMAT

class CoreTests(unittest.TestCase):
    NODE_WXID="wx_core"  # 0.1.4 数据适配：统一配置节点
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=Database(Path(self.tmp.name)/"test.db"); self.repo=TaskRepository(self.db)
        self.node=NodeService(self.db); self.node.configure(self.NODE_WXID)
    def tearDown(self): self.tmp.cleanup()
    def test_create_and_read_task(self):
        tid=self.repo.create(Task(group_name="测试群",message="测试消息",scheduled_at="2099-01-01T09:00:00"))
        self.assertEqual(self.repo.get(tid)["group_name"],"测试群")
    def test_sync_deduplicates_external_id(self):
        svc=SyncService(self.repo); item={"external_task_id":"A1","wxid":self.NODE_WXID,"group_name":"群","message":"内容","scheduled_at":"2099-01-01T09:00:00"}
        # 0.1.4 返回结构扩键适配（豁免记录）：新增两个 wxid 细分计数键
        self.assertEqual(svc.import_tasks([item,item]),{"inserted":1,"skipped":1,"skipped_wxid_mismatch":0,"skipped_wxid_empty":0})
    def test_mock_sender_is_explicitly_simulated(self):
        result=MockWeComSender().send("wx","群","你好")
        self.assertTrue(result.success); self.assertTrue(result.simulated); self.assertIn("未实际发送",result.detail)
    def test_scheduler_processes_due_task(self):
        tid=self.repo.create(Task(wxid=self.NODE_WXID,group_name="群",message="内容",scheduled_at="2020-01-01T00:00:00"))
        result=TaskScheduler(self.repo).run_due()
        self.assertEqual(len(result),1); self.assertEqual(result[0]["task_id"],tid)
        self.assertEqual(self.repo.get(tid)["status"],"simulated")
    def test_missing_external_id_skipped(self):
        # 0.1.4 返回结构扩键适配（豁免记录）
        self.assertEqual(SyncService(self.repo).import_tasks([{"group_name":"群"}]),{"inserted":0,"skipped":1,"skipped_wxid_mismatch":0,"skipped_wxid_empty":0})

class MigrationTests(unittest.TestCase):
    """schema 版本化：空库/旧库/已置位/未来版本四态 + 数据保留。"""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "test.db"
    def tearDown(self): self.tmp.cleanup()

    def test_fresh_db_gets_version(self):
        Database(self.path)
        conn = sqlite3.connect(self.path)
        try: self.assertEqual(get_user_version(conn), SCHEMA_VERSION)
        finally: conn.close()

    def test_legacy_db_upgraded_data_preserved(self):
        # 手工构造 0.1.0 旧库（user_version=0），写入任务与日志
        from taskpilot.database import SCHEMA
        conn = sqlite3.connect(self.path)
        conn.executescript(SCHEMA)
        conn.execute("INSERT INTO tasks(group_name,message,scheduled_at) VALUES('旧群','旧消息','2099-01-01T09:00:00')")
        conn.execute("INSERT INTO send_logs(task_id,success,detail) VALUES(1,1,'旧日志')")
        conn.commit(); conn.close()
        db = Database(self.path)  # 升级打开
        repo = TaskRepository(db)
        self.assertEqual(repo.get(1)["group_name"], "旧群")
        self.assertEqual(repo.list_send_logs()[0]["detail"], "旧日志")
        conn = sqlite3.connect(self.path)
        try: self.assertEqual(get_user_version(conn), SCHEMA_VERSION)
        finally: conn.close()

    def test_idempotent_reopen(self):
        Database(self.path); Database(self.path)
        conn = sqlite3.connect(self.path)
        try: self.assertEqual(get_user_version(conn), SCHEMA_VERSION)
        finally: conn.close()

    def test_future_version_rejected(self):
        Database(self.path)
        conn = sqlite3.connect(self.path)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}"); conn.commit(); conn.close()
        with self.assertRaises(SchemaVersionError):
            Database(self.path)

class TimeConventionTests(unittest.TestCase):
    """时间统一：到期边界（含等于）、未来任务不动、畸形时间被拒。"""
    NODE_WXID = "wx_core"  # 0.1.4 数据适配
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db"); self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db); self.node.configure(self.NODE_WXID)
    def tearDown(self): self.tmp.cleanup()

    def test_due_boundary_inclusive(self):
        now = datetime(2026, 12, 21, 10, 0, 0)
        tid = self.repo.create(Task(wxid=self.NODE_WXID, group_name="群", message="内容", scheduled_at=now.strftime(SCHEDULED_AT_FORMAT)))
        outcomes = TaskScheduler(self.repo).run_due(now=now)
        self.assertEqual([o["task_id"] for o in outcomes], [tid])

    def test_future_task_not_executed(self):
        future = (datetime.now() + timedelta(days=1)).strftime(SCHEDULED_AT_FORMAT)
        self.repo.create(Task(group_name="群", message="内容", scheduled_at=future))
        self.assertEqual(TaskScheduler(self.repo).run_due(), [])

    def test_normalize_accepts_space_format(self):
        self.assertEqual(normalize_scheduled_at("2026-12-21 10:00:00"), "2026-12-21T10:00:00")

    def test_normalize_rejects_bad_values(self):
        for bad in ("", "not-a-time", "2026-13-40T99:99:99", "2026-12-21T10:00:00+08:00"):
            with self.assertRaises(SyncError) as ctx:
                normalize_scheduled_at(bad)
            self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)

    def test_import_rejects_bad_time_as_failed(self):
        svc = SyncService(self.repo)
        item = {"external_task_id": "B1", "wxid": self.NODE_WXID, "group_name": "群", "message": "内容", "scheduled_at": "坏时间"}
        result = svc.import_tasks([item], detailed=True)
        self.assertEqual(result["inserted"], 0); self.assertEqual(result["failed"], 1)
        self.assertEqual(result["errors"][0]["kind"], "format")

class SchedulerGuardTests(unittest.TestCase):
    """调度防重复：run_due 幂等、失败→failed、条件更新。"""
    NODE_WXID = "wx_core"  # 0.1.4 数据适配
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db"); self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db); self.node.configure(self.NODE_WXID)
    def tearDown(self): self.tmp.cleanup()

    def test_run_due_idempotent(self):
        tid = self.repo.create(Task(wxid=self.NODE_WXID, group_name="群", message="内容", scheduled_at="2020-01-01T00:00:00"))
        sched = TaskScheduler(self.repo)
        self.assertEqual(len(sched.run_due()), 1)
        self.assertEqual(sched.run_due(), [])
        self.assertEqual(len(self.repo.list_send_logs(tid)), 1)  # 日志不重复

    def test_failed_send_sets_failed_and_logs(self):
        tid = self.repo.create(Task(wxid=self.NODE_WXID, group_name="群", message="内容", scheduled_at="2020-01-01T00:00:00"))
        class FailingSender:
            def send(self, wxid, group, message):
                from taskpilot.models import SendResult
                return SendResult(False, "模拟失败", True)
        outcomes = TaskScheduler(self.repo, sender=FailingSender()).run_due()
        self.assertFalse(outcomes[0]["success"])
        self.assertEqual(self.repo.get(tid)["status"], "failed")
        logs = self.repo.list_send_logs(tid)
        self.assertEqual(len(logs), 1); self.assertEqual(logs[0]["success"], 0); self.assertEqual(logs[0]["simulated"], 1)

    def test_set_status_if_pending_conditional(self):
        tid = self.repo.create(Task(wxid=self.NODE_WXID, group_name="群", message="内容", scheduled_at="2020-01-01T00:00:00"))
        self.assertTrue(self.repo.set_status_if_pending(tid, "simulated"))
        self.assertFalse(self.repo.set_status_if_pending(tid, "simulated"))  # 第二次条件不满足

class EditPreserveTests(unittest.TestCase):
    """编辑保状态：仓储层 update 保留 status/source/external_task_id（UI 回填逻辑的数据层验证）。"""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db"); self.repo = TaskRepository(self.db)
    def tearDown(self): self.tmp.cleanup()

    def test_update_preserves_status_source_external_id(self):
        tid = self.repo.create(Task(external_task_id="E1", group_name="群", message="内容",
                                    scheduled_at="2020-01-01T00:00:00", status="simulated", source="api"))
        row = self.repo.get(tid)
        edited = Task(id=tid, external_task_id=row["external_task_id"], group_name="新群名", message="新内容",
                      scheduled_at=row["scheduled_at"], status=row["status"], source=row["source"])
        self.repo.update(edited)
        after = self.repo.get(tid)
        self.assertEqual(after["group_name"], "新群名")
        self.assertEqual(after["status"], "simulated")
        self.assertEqual(after["source"], "api")
        self.assertEqual(after["external_task_id"], "E1")

class SyncAdapterTests(unittest.TestCase):
    """适配器与错误分类：模拟同步、网络/鉴权/服务端错误、坏数据、占位语义。"""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db"); self.repo = TaskRepository(self.db)
        # 0.1.4 数据适配：节点配置为 Mock 默认示例任务的 wxid（demo_wxid）
        self.node = NodeService(self.db); self.node.configure("demo_wxid")
    def tearDown(self): self.tmp.cleanup()

    def test_mock_sync_inserts_and_marks_simulated(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter())
        result = svc.sync_now()
        self.assertEqual(result["inserted"], 1); self.assertTrue(result["simulated"])
        self.assertEqual(self.repo.list_all()[0]["source"], "api")

    def test_sync_error_kinds_reported(self):
        for kind in (SyncErrorKind.NETWORK, SyncErrorKind.AUTH, SyncErrorKind.SERVER):
            svc = SyncService(self.repo, adapter=MockTaskAdapter(error=SyncError(kind, f"模拟{kind.value}错误")))
            result = svc.sync_now()
            self.assertEqual(result["failed"], 1)
            self.assertEqual(result["errors"][0]["kind"], kind.value)

    def test_non_list_response_is_format_error(self):
        class BadAdapter(MockTaskAdapter):
            def fetch_tasks(self): return {"not": "a list"}
        result = SyncService(self.repo, adapter=BadAdapter()).sync_now()
        self.assertEqual(result["errors"][0]["kind"], "format")

    def test_sync_now_without_adapter_stays_placeholder(self):
        with self.assertRaises(NotImplementedError):
            SyncService(self.repo).sync_now()

    def test_bad_record_does_not_drop_batch(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[
            "坏记录",
            {"external_task_id": "G1", "wxid": "demo_wxid", "group_name": "群", "message": "内容", "scheduled_at": "2099-01-01T09:00:00"},
        ]))
        result = svc.sync_now()
        self.assertEqual(result["inserted"], 1); self.assertEqual(result["failed"], 1)

class SettingsTests(unittest.TestCase):
    """同步间隔：默认值、持久化、非法值钳制。"""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db"); self.repo = TaskRepository(self.db)
        self.svc = SettingsService(self.repo)
    def tearDown(self): self.tmp.cleanup()

    def test_default_interval(self):
        self.assertEqual(self.svc.get_sync_interval(), 30)

    def test_set_and_persist(self):
        self.assertEqual(self.svc.set_sync_interval(60), 60)
        self.assertEqual(SettingsService(self.repo).get_sync_interval(), 60)

    def test_clamp_invalid_values(self):
        self.assertEqual(clamp_sync_interval(0), 5)
        self.assertEqual(clamp_sync_interval(-10), 5)
        self.assertEqual(clamp_sync_interval(99999), 3600)
        self.assertEqual(clamp_sync_interval("abc"), 30)
        self.assertEqual(clamp_sync_interval(None), 30)

class ConnectionTests(unittest.TestCase):
    """连接管理：批量操作后数据库文件可立即删除（Windows 下连接未关闭会占用文件）。"""
    def test_connections_closed_after_operations(self):
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "test.db"
        db = Database(path); repo = TaskRepository(db)
        for i in range(20):
            repo.create(Task(group_name="群", message="内容", scheduled_at="2099-01-01T09:00:00"))
        repo.list_all(); repo.get(1); repo.set_status(1, "simulated")
        repo.add_send_log(1, True, "测试", True); repo.list_send_logs()
        repo.set_setting("k", "v"); repo.get_setting("k")
        TaskScheduler(repo).run_due(now=datetime(2099, 1, 1))
        path.unlink()  # 若仍有未关闭连接，Windows 上此处会 PermissionError
        tmp.cleanup()

if __name__ == "__main__": unittest.main()
