"""0.1.6 TP-016 专项测试：外部平台任务同步基础模块与 API 任务群配置。

覆盖任务书 §11 清单：API 配置 / 任务同步 / 节点规则 / 自动同步 / API 任务群 /
外部状态 / 数据库迁移兼容 / 任务展示 / GUI（offscreen）。

真实性说明：
- 全部同步均为 MockTaskAdapter 模拟数据源验证，不连接任何外部平台，
  不发起真实 API 请求；test_connection 断言"不伪造连接成功"。
- GUI 部分在 offscreen 离屏环境驱动真实控件，不等同真实桌面交互
  （真实桌面验收在测试报告标注"未验证"）；QMessageBox 以桩替换防阻塞。
- 旧测试零删除零降断言；本文件全部为新增。
"""
import json
import logging
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from taskpilot.config import SYNC_INTERVAL_SECONDS
from taskpilot.database import Database
from taskpilot.migrations import (SCHEMA_VERSION, API_CONFIG_KEY, API_TASK_GROUP_CONFIG_KEY,
                                  NODE_CHANGE_LOCK_KEY, get_user_version)
from taskpilot.models import Task, ExternalTask, task_display_name
from taskpilot.repository import TaskRepository
from taskpilot.services.api_config_service import (ApiConfigService, mask_api_key,
                                                   validate_base_url)
from taskpilot.services.external_status_service import ExternalStatusService
from taskpilot.services.node_service import NodeService
from taskpilot.services.settings_service import SettingsService
from taskpilot.services.sync_service import (SyncService, MockTaskAdapter, SyncError,
                                             SyncErrorKind)
from taskpilot.services.task_group_service import TaskGroupService

try:
    from PySide6.QtWidgets import QApplication, QMessageBox, QLineEdit
    from PySide6.QtCore import QCoreApplication
    PYSIDE_AVAILABLE = True
except ImportError:
    PYSIDE_AVAILABLE = False

if PYSIDE_AVAILABLE:
    from taskpilot.ui.main_window import MainWindow, ApiConfigDialog, TaskGroupDialog

NOW = datetime(2026, 12, 21, 10, 0, 0)
FUTURE = "2099-01-01T09:00:00"
PAST = "2020-01-01T00:00:00"
SECRET_KEY = "sk-TP016-SECRET-abcdef123456"


def fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


class BaseCase(unittest.TestCase):
    NODE_WXID = "wx_api"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "api.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(self.NODE_WXID)

    def tearDown(self):
        self.tmp.cleanup()

    def record(self, external_id="API20261222001", **kw):
        base = {"external_task_id": external_id, "title": "每日业务通知",
                "wxid": self.NODE_WXID, "group_name": "外部平台群A",
                "message": "通知内容", "scheduled_at": FUTURE, "status": "pending"}
        base.update(kw)
        return base

    def make_task(self, **kw) -> int:
        defaults = dict(wxid=self.NODE_WXID, group_name="群", message="内容", scheduled_at=PAST)
        defaults.update(kw)
        return self.repo.create(Task(**defaults))


# ---------------------------------------------------------------- API 配置

class ApiConfigTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.api = ApiConfigService(self.repo)

    def test_default_config(self):
        config = self.api.get_config()
        self.assertEqual(config["base_url"], "")
        self.assertEqual(config["api_key"], "")
        self.assertTrue(config["auto_sync_enabled"])
        self.assertEqual(config["connection_state"], "unconfigured")
        self.assertIsNone(config["last_sync_at"])

    def test_save_config(self):
        self.api.save_config("https://api.example.com", SECRET_KEY)
        config = self.api.get_config()
        self.assertEqual(config["base_url"], "https://api.example.com")
        self.assertEqual(config["api_key"], SECRET_KEY)
        self.assertEqual(config["connection_state"], "mock_only")
        self.assertTrue(self.api.real_sync_ready())

    def test_modify_config(self):
        self.api.save_config("https://a.example.com", "key1")
        self.api.save_config("https://b.example.com", "key2")
        config = self.api.get_config()
        self.assertEqual(config["base_url"], "https://b.example.com")
        self.assertEqual(config["api_key"], "key2")

    def test_clear_config(self):
        self.api.save_config("https://a.example.com", SECRET_KEY)
        self.api.set_auto_sync_enabled(False)
        self.api.clear_config()
        config = self.api.get_config()
        self.assertEqual(config["base_url"], "")
        self.assertEqual(config["api_key"], "")
        self.assertEqual(config["connection_state"], "unconfigured")
        self.assertFalse(self.api.real_sync_ready())
        self.assertFalse(config["auto_sync_enabled"])  # 开关保留

    def test_config_survives_restart(self):
        self.api.save_config("https://api.example.com", SECRET_KEY)
        self.api.set_auto_sync_enabled(False)
        db2 = Database(self.db.path)  # 重开同一数据库（模拟程序重启）
        api2 = ApiConfigService(TaskRepository(db2))
        config = api2.get_config()
        self.assertEqual(config["base_url"], "https://api.example.com")
        self.assertEqual(config["api_key"], SECRET_KEY)
        self.assertFalse(config["auto_sync_enabled"])

    def test_invalid_url_rejected(self):
        for bad in ("ftp://x.com", "not a url", "http://", "example.com"):
            with self.assertRaises(ValueError):
                validate_base_url(bad)
        self.assertEqual(validate_base_url(""), "")
        self.assertEqual(validate_base_url("https://x.com/api"), "https://x.com/api")

    def test_empty_key_blocks_real_sync(self):
        self.api.save_config("https://api.example.com", "")
        self.assertFalse(self.api.real_sync_ready())
        self.api.save_config("", SECRET_KEY)
        self.assertFalse(self.api.real_sync_ready())

    def test_key_never_in_logs(self):
        with self.assertLogs("taskpilot", level="DEBUG") as captured:
            self.api.save_config("https://api.example.com", SECRET_KEY)
            self.api.clear_config()
            self.api.save_config("https://api.example.com", SECRET_KEY)
            self.api.test_connection()
            self.api.record_sync_result({"inserted": 1, "skipped": 0, "failed": 0, "simulated": True})
        joined = "\n".join(captured.output)
        self.assertNotIn(SECRET_KEY, joined)
        self.assertIn("****", joined)  # 掩码出现

    def test_mask_api_key(self):
        self.assertEqual(mask_api_key(""), "")
        masked = mask_api_key(SECRET_KEY)
        self.assertNotIn(SECRET_KEY, masked)
        self.assertTrue(masked.startswith("****"))

    def test_test_connection_never_fakes_success(self):
        result = self.api.test_connection()
        self.assertFalse(result["ok"])
        self.assertIn("尚未配置真实接口", result["message"])
        self.api.save_config("https://api.example.com", SECRET_KEY)
        result = self.api.test_connection()
        self.assertFalse(result["ok"])  # 已配置也不伪造成功（无真实 API 资料）
        self.assertIn("尚未配置真实接口", result["message"])
        self.assertNotIn(SECRET_KEY, result["message"])

    def test_record_sync_result(self):
        self.api.record_sync_result({"inserted": 2, "skipped": 1, "failed": 0, "simulated": True})
        config = self.api.get_config()
        self.assertIsNotNone(config["last_sync_at"])
        self.assertEqual(config["last_sync_result"]["inserted"], 2)
        self.assertIsNone(config["last_sync_error"])
        self.api.record_sync_result({"inserted": 0, "skipped": 0, "failed": 1, "simulated": True},
                                    error="network: 模拟网络失败")
        config = self.api.get_config()
        self.assertEqual(config["last_sync_error"], "network: 模拟网络失败")

    def test_auto_sync_switch_persist(self):
        self.api.set_auto_sync_enabled(False)
        self.assertFalse(ApiConfigService(self.repo).get_config()["auto_sync_enabled"])
        self.api.set_auto_sync_enabled(True)
        self.assertTrue(ApiConfigService(self.repo).get_config()["auto_sync_enabled"])

    def test_corrupt_config_falls_back(self):
        self.repo.set_setting(API_CONFIG_KEY, "{损坏的JSON")
        config = self.api.get_config()
        self.assertEqual(config["base_url"], "")
        self.assertEqual(config["connection_state"], "unconfigured")


# ---------------------------------------------------------------- 任务同步

class SyncEngineTests(BaseCase):
    def test_mock_normal_fetch_full_chain(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
        result = svc.sync_now()
        self.assertEqual(result["fetched"], 1)
        self.assertEqual(result["inserted"], 1)
        self.assertTrue(result["simulated"])
        row = self.repo.find_external("API20261222001")
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["title"], "每日业务通知")
        self.assertEqual(row["source"], "api")
        self.assertEqual(row["group_name"], "外部平台群A")  # 原始群名保留
        self.assertIsNotNone(row["synced_at"])
        meta = self.repo.get_external_meta("API20261222001")
        self.assertEqual(meta["task_id"], row["id"])
        self.assertEqual(meta["title"], "每日业务通知")
        self.assertEqual(meta["status"], "pending")
        self.assertNotIn(SECRET_KEY, meta["raw_json"])

    def test_seven_statistics(self):
        records = [
            self.record("S1"),                                   # 新增
            self.record("S2", wxid="other_wxid"),                # wxid 不匹配
            self.record("S3", wxid=""),                          # wxid 为空
            self.record("S4", wxid=None),                        # NULL
            self.record("S5", scheduled_at="非法时间"),           # 格式错误→failed
            self.record("", title="缺ID"),                       # 缺 ID→skipped_format
            "不是字典",                                          # failed
        ]
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=records))
        r = svc.sync_now()
        self.assertEqual(r["fetched"], 7)
        self.assertEqual(r["inserted"], 1)
        self.assertEqual(r["skipped_wxid_mismatch"], 1)
        self.assertEqual(r["skipped_wxid_empty"], 2)
        self.assertEqual(r["skipped_format"], 1)
        self.assertEqual(r["failed"], 2)
        self.assertEqual(r["skipped"], 4)  # 兼容口径合计=不匹配1+空2+格式1（failed 不计入）
        # 重复再同步：S1 重复跳过
        r2 = svc.sync_now()
        self.assertEqual(r2["inserted"], 0)
        self.assertEqual(r2["skipped_duplicate"], 1)

    def test_dedup_external_id(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
        svc.sync_now()
        r = svc.sync_now()
        self.assertEqual(r["inserted"], 0)
        self.assertEqual(r["skipped_duplicate"], 1)
        self.assertEqual(len(self.repo.list_all()), 1)

    def test_single_bad_record_does_not_lose_batch(self):
        records = [self.record("B1"), {"external_task_id": "B2", "wxid": self.NODE_WXID},
                   self.record("B3")]
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=records))
        r = svc.sync_now()
        self.assertEqual(r["inserted"], 2)  # B2 缺必填被跳过，B1/B3 正常入库
        self.assertIsNotNone(self.repo.find_external("B1"))
        self.assertIsNotNone(self.repo.find_external("B3"))

    def test_batch_network_error_keeps_tasks(self):
        tid = self.make_task(external_task_id="KEEP-1")
        svc = SyncService(self.repo, adapter=MockTaskAdapter(
            error=SyncError(SyncErrorKind.NETWORK, "模拟网络中断")))
        r = svc.sync_now()
        self.assertEqual(r["failed"], 1)
        self.assertEqual(r["inserted"], 0)
        self.assertEqual(r["errors"][0]["kind"], "network")
        self.assertIsNotNone(self.repo.get(tid))  # 已有任务不被破坏
        config = ApiConfigService(self.repo).get_config()
        self.assertIn("模拟网络中断", config["last_sync_error"])

    def test_sync_interrupted_then_retry(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(
            error=SyncError(SyncErrorKind.NETWORK, "中断")))
        self.assertEqual(svc.sync_now()["failed"], 1)
        svc.adapter = MockTaskAdapter(records=[self.record()])  # 恢复后重试
        r = svc.sync_now()
        self.assertEqual(r["inserted"], 1)

    def test_concurrent_sync_no_duplicate(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
        results = []

        def worker():
            results.append(svc.sync_now())

        threads = [threading.Thread(target=worker) for _ in range(6)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(sum(r["inserted"] for r in results), 1)  # 恰一入库
        self.assertEqual(len(self.repo.list_all()), 1)
        self.assertTrue(any(r.get("busy") for r in results) or
                        sum(r["skipped_duplicate"] for r in results) >= 5)

    def test_sync_lock_busy_returns_skip(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
        svc._sync_lock.acquire()
        try:
            r = svc.sync_now()
            self.assertTrue(r["busy"])
            self.assertEqual(r["inserted"], 0)
        finally:
            svc._sync_lock.release()
        self.assertEqual(svc.sync_now()["inserted"], 1)  # 释放后正常

    def test_external_task_standard_object(self):
        ext = ExternalTask(external_task_id="E1", title="标题", wxid=self.NODE_WXID,
                           group_name="群", message="内容", scheduled_at=FUTURE,
                           status="paused", source="api",
                           external_created_at="2026-12-20T08:00:00",
                           external_updated_at="2026-12-21T08:00:00")
        rec = ext.to_record()
        self.assertEqual(rec["external_task_id"], "E1")
        self.assertEqual(rec["created_at"], "2026-12-20T08:00:00")
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[rec]))
        r = svc.sync_now()
        self.assertEqual(r["inserted"], 1)
        row = self.repo.find_external("E1")
        self.assertEqual(row["status"], "paused")  # 外部暂停→本地不可调度
        self.assertEqual(row["external_status"], "paused")
        self.assertEqual(row["external_created_at"], "2026-12-20T08:00:00")
        self.assertEqual(self.repo.due_tasks(fmt(NOW)), [])  # 暂停任务不被领取

    def test_raw_json_redacts_credentials(self):
        rec = self.record("R1")
        rec["api_key"] = SECRET_KEY
        rec["token"] = "tok-secret"
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[rec]))
        svc.sync_now()
        meta = self.repo.get_external_meta("R1")
        self.assertNotIn(SECRET_KEY, meta["raw_json"])
        self.assertNotIn("tok-secret", meta["raw_json"])
        self.assertIn("已移除凭据类字段", meta["redact_note"])

    def test_sync_result_recorded_to_config(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
        svc.sync_now()
        config = ApiConfigService(self.repo).get_config()
        self.assertIsNotNone(config["last_sync_at"])
        self.assertEqual(config["last_sync_result"]["inserted"], 1)
        self.assertTrue(config["last_sync_result"]["simulated"])


# ---------------------------------------------------------------- 节点规则

class NodeRuleSyncTests(BaseCase):
    def test_exact_match_imported(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
        self.assertEqual(svc.sync_now()["inserted"], 1)

    def test_mismatch_rejected(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(
            records=[self.record(wxid="wx_other")]))
        r = svc.sync_now()
        self.assertEqual(r["inserted"], 0)
        self.assertEqual(r["skipped_wxid_mismatch"], 1)
        self.assertEqual(self.repo.list_all(), [])

    def test_empty_wxid_rejected(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record(wxid="")]))
        r = svc.sync_now()
        self.assertEqual(r["inserted"], 0)
        self.assertEqual(r["skipped_wxid_empty"], 1)

    def test_null_wxid_rejected(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record(wxid=None)]))
        r = svc.sync_now()
        self.assertEqual(r["inserted"], 0)
        self.assertEqual(r["skipped_wxid_empty"], 1)
        row_count = len(self.repo.list_all())
        self.assertEqual(row_count, 0)

    def test_whitespace_wxid_rejected(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record(wxid="   ")]))
        r = svc.sync_now()
        self.assertEqual(r["inserted"], 0)
        self.assertEqual(r["skipped_wxid_empty"], 1)

    def test_unconfigured_node_rejects_all(self):
        tmp2 = tempfile.TemporaryDirectory()
        try:
            db2 = Database(Path(tmp2.name) / "empty.db")
            repo2 = TaskRepository(db2)
            svc = SyncService(repo2, adapter=MockTaskAdapter(records=[self.record()]))
            r = svc.sync_now()
            self.assertEqual(r["inserted"], 0)
            self.assertEqual(r["skipped"], 1)
            self.assertEqual(r["errors"][0]["kind"], "node")
            self.assertEqual(repo2.list_all(), [])
        finally:
            tmp2.cleanup()

    def test_sync_during_node_change_rejected(self):
        self.repo.set_setting(NODE_CHANGE_LOCK_KEY, json.dumps({"wxid": "wx_new"}))
        try:
            svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
            r = svc.sync_now()
            self.assertEqual(r["inserted"], 0)
            self.assertEqual(r["skipped_node_change"], 1)
            self.assertEqual(r["errors"][0]["kind"], "node_change")
            self.assertEqual(self.repo.list_all(), [])  # 不入库
        finally:
            self.repo.set_setting(NODE_CHANGE_LOCK_KEY, "")
            with self.db.transaction() as c:
                c.execute("DELETE FROM app_settings WHERE key=?", (NODE_CHANGE_LOCK_KEY,))
        # 修改完成后重新同步正常
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
        self.assertEqual(svc.sync_now()["inserted"], 1)

    def test_mismatch_task_never_schedulable(self):
        # 直接构造不匹配任务（绕过导入过滤的极端情形）：调度校验仍拒绝
        tid = self.make_task(external_task_id="MM-1", wxid="wx_other")
        ok, _ = self.node.validate_task_wxid(self.repo.get(tid)["wxid"])
        self.assertFalse(ok)


# ---------------------------------------------------------------- 自动同步

class AutoSyncTests(BaseCase):
    def test_default_interval_30(self):
        self.assertEqual(SettingsService(self.repo).get_sync_interval(), SYNC_INTERVAL_SECONDS)
        self.assertEqual(SYNC_INTERVAL_SECONDS, 30)

    def test_interval_change_clamped(self):
        settings = SettingsService(self.repo)
        self.assertEqual(settings.set_sync_interval(60), 60)
        self.assertEqual(settings.get_sync_interval(), 60)
        self.assertEqual(settings.set_sync_interval(1), 5)      # 下限
        self.assertEqual(settings.set_sync_interval(99999), 3600)  # 上限

    def test_worker_prevents_overlap(self):
        from taskpilot.workers import SyncWorker
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
        worker = SyncWorker(svc)
        worker._busy = True
        skipped = []
        worker.skipped.connect(lambda: skipped.append(1))
        worker.run_once()
        self.assertEqual(len(skipped), 1)
        self.assertEqual(self.repo.list_all(), [])  # 忙碌时不启动新同步

    def test_worker_stop_flag_blocks_new_sync(self):
        from taskpilot.workers import SyncWorker
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
        worker = SyncWorker(svc)
        worker.request_stop()
        worker.run_once()
        self.assertEqual(self.repo.list_all(), [])  # 关闭流程中不再启动

    def test_pause_resume_persist(self):
        api = ApiConfigService(self.repo)
        api.set_auto_sync_enabled(False)
        self.assertFalse(api.get_config()["auto_sync_enabled"])
        api.set_auto_sync_enabled(True)
        self.assertTrue(api.get_config()["auto_sync_enabled"])


# ---------------------------------------------------------------- API 任务群

class TaskGroupTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.groups = TaskGroupService(self.repo)

    def test_save_group_name(self):
        self.groups.set_group_name("默认API群")
        self.assertEqual(self.groups.get_config()["default_group_name"], "默认API群")

    def test_modify_group_name(self):
        self.groups.set_group_name("群A")
        self.groups.set_group_name("群B")
        self.assertEqual(self.groups.get_config()["default_group_name"], "群B")

    def test_disable_enable(self):
        self.groups.set_enabled(True)
        self.assertTrue(self.groups.get_config()["enabled"])
        self.groups.set_enabled(False)
        self.assertFalse(self.groups.get_config()["enabled"])

    def test_config_survives_restart(self):
        self.groups.set_group_name("默认API群")
        self.groups.set_enabled(True)
        db2 = Database(self.db.path)
        groups2 = TaskGroupService(TaskRepository(db2))
        self.assertEqual(groups2.get_config()["default_group_name"], "默认API群")
        self.assertTrue(groups2.get_config()["enabled"])

    def test_original_group_name_preserved_on_import(self):
        self.groups.set_group_name("默认API群")
        self.groups.set_enabled(True)
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]),
                          task_group=self.groups)
        svc.sync_now()
        row = self.repo.find_external("API20261222001")
        self.assertEqual(row["group_name"], "外部平台群A")  # 不被默认群名覆盖
        meta = self.repo.get_external_meta("API20261222001")
        self.assertEqual(meta["group_name"], "外部平台群A")

    def test_missing_mapping_safe(self):
        self.groups.set_enabled(True)
        mapped, status = self.groups.resolve_group("外部平台群A")
        self.assertIsNone(mapped)
        self.assertEqual(status, "unmapped")  # 不自动等同实际企微群名

    def test_disabled_mapping_safe(self):
        mapped, status = self.groups.resolve_group("外部平台群A")
        self.assertIsNone(mapped)
        self.assertEqual(status, "disabled")

    def test_explicit_mapping_structure_reserved(self):
        self.groups.set_enabled(True)  # 映射仅在配置启用时生效（停用一律 disabled）
        config = self.groups.get_config()
        config["mappings"] = {"外部平台群A": "实际企微群X"}
        self.repo.set_setting(API_TASK_GROUP_CONFIG_KEY, json.dumps(config, ensure_ascii=False))
        mapped, status = self.groups.resolve_group("外部平台群A")
        self.assertEqual(mapped, "实际企微群X")
        self.assertEqual(status, "mapped")


# ---------------------------------------------------------------- 外部状态

class ExternalStatusTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.status = ExternalStatusService(self.repo)

    def test_paused_blocks_scheduling(self):
        tid = self.make_task(external_task_id="P1")
        r = self.status.apply_external_status(tid, "paused")
        self.assertTrue(r["changed"])
        self.assertEqual(self.repo.get(tid)["status"], "paused")
        self.assertEqual(self.repo.due_tasks(fmt(NOW)), [])

    def test_stopped_blocks_scheduling(self):
        tid = self.make_task(external_task_id="P2")
        self.status.apply_external_status(tid, "stopped")
        self.assertEqual(self.repo.get(tid)["status"], "stopped")
        self.assertEqual(self.repo.due_tasks(fmt(NOW)), [])

    def test_completed_terminal(self):
        tid = self.make_task(external_task_id="P3")
        self.status.apply_external_status(tid, "completed")
        self.assertEqual(self.repo.get(tid)["status"], "completed")
        self.assertEqual(self.repo.due_tasks(fmt(NOW)), [])

    def test_cancelled_terminal(self):
        tid = self.make_task(external_task_id="P4")
        self.status.apply_external_status(tid, "cancelled")
        self.assertEqual(self.repo.get(tid)["status"], "cancelled")

    def test_unknown_status_safe_pause_and_log(self):
        tid = self.make_task(external_task_id="P5")
        r = self.status.apply_external_status(tid, "weird_state")
        self.assertFalse(r["known"])
        self.assertEqual(self.repo.get(tid)["status"], "paused")  # 不执行
        logs = self.repo.list_sync_status_logs(tid)
        self.assertEqual(logs[-1]["external_status"], "weird_state")
        self.assertIn("未知外部状态", logs[-1]["reason"])

    def test_status_log_records_source_time_before_after(self):
        tid = self.make_task(external_task_id="P6")
        self.status.apply_external_status(tid, "paused", source="api")
        logs = self.repo.list_sync_status_logs(tid)
        self.assertEqual(len(logs), 1)
        entry = logs[0]
        self.assertEqual(entry["source"], "api")
        self.assertEqual(entry["from_status"], "pending")
        self.assertEqual(entry["to_status"], "paused")
        self.assertIsNotNone(entry["created_at"])

    def test_sending_stop_does_not_fake_cancel(self):
        tid = self.make_task(external_task_id="P7")
        token = self.repo.claim_task(tid, fmt(NOW))
        self.assertIsNotNone(token)  # 任务进入 sending（在途）
        r = self.status.apply_external_status(tid, "stopped")
        self.assertFalse(r["changed"])
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "sending")  # 不改库假装停止
        self.assertEqual(row["claimed_at"], token)  # 发送保护完整
        logs = self.repo.list_sync_status_logs(tid)
        self.assertEqual(logs[-1]["to_status"], "sending")  # 只记日志

    def test_needs_review_not_overwritten(self):
        tid = self.make_task(external_task_id="P8")
        self.repo.set_status(tid, "needs_review")
        r = self.status.apply_external_status(tid, "cancelled")
        self.assertFalse(r["changed"])
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")

    def test_terminal_not_overwritten(self):
        tid = self.make_task(external_task_id="P9")
        self.repo.set_status(tid, "simulated")
        r = self.status.apply_external_status(tid, "pending")
        self.assertFalse(r["changed"])
        self.assertEqual(self.repo.get(tid)["status"], "simulated")

    def test_status_sync_error_keeps_original(self):
        tid = self.make_task(external_task_id="P10")
        with patch.object(self.repo, "apply_external_status", side_effect=sqlite3.OperationalError("模拟落库失败")):
            r = self.status.apply_external_status(tid, "paused")
        self.assertFalse(r["changed"])
        self.assertEqual(self.repo.get(tid)["status"], "pending")  # 保留原状态
        self.assertIn("状态同步异常", r["reason"])

    def test_repeat_sync_applies_external_pause(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
        svc.sync_now()
        tid = self.repo.find_external("API20261222001")["id"]
        svc.adapter = MockTaskAdapter(records=[self.record(status="paused")])
        r = svc.sync_now()
        self.assertEqual(r["inserted"], 0)          # 不重复入库
        self.assertEqual(r["status_changes"], 1)
        self.assertEqual(self.repo.get(tid)["status"], "paused")
        self.assertEqual(self.repo.due_tasks(fmt(NOW)), [])

    def test_repeat_sync_stop_sending_protected(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(
            records=[self.record(scheduled_at=PAST)]))
        svc.sync_now()
        tid = self.repo.find_external("API20261222001")["id"]
        token = self.repo.claim_task(tid, fmt(NOW))
        self.assertIsNotNone(token)
        svc.adapter = MockTaskAdapter(records=[self.record(scheduled_at=PAST, status="stopped")])
        r = svc.sync_now()
        self.assertEqual(r["status_changes"], 0)
        self.assertEqual(self.repo.get(tid)["status"], "sending")  # 在途保护

    def test_import_with_paused_status_not_schedulable(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(
            records=[self.record(status="paused", scheduled_at=PAST)]))
        r = svc.sync_now()
        self.assertEqual(r["inserted"], 1)
        self.assertEqual(self.repo.due_tasks(fmt(NOW)), [])

    def test_import_unknown_status_paused_with_note(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(
            records=[self.record(status="mystery")]))
        svc.sync_now()
        row = self.repo.find_external("API20261222001")
        self.assertEqual(row["status"], "paused")
        self.assertIn("未知外部状态", row["sync_error"])


# ---------------------------------------------------------------- 迁移兼容

class MigrationV6Tests(BaseCase):
    def test_v5_to_v6_zero_loss(self):
        tid = self.make_task(external_task_id="LEGACY-V5", group_name="历史群", message="历史消息")
        self.repo.add_send_log(tid, True, "历史发送日志")
        logs_before = self.repo.list_send_logs()
        tasks_before = self.repo.list_all()
        # 构造真实 v5 结构：去掉 v6 新列与新表，版本回置 5
        with self.db.transaction() as c:
            for col in ("title", "external_status", "external_created_at",
                        "external_updated_at", "synced_at", "sync_error"):
                c.execute(f"ALTER TABLE tasks DROP COLUMN {col}")
            c.execute("DROP TABLE task_external_meta")
            c.execute("DROP TABLE sync_status_logs")
            c.execute("DELETE FROM app_settings WHERE key IN (?,?)",
                      (API_CONFIG_KEY, API_TASK_GROUP_CONFIG_KEY))
            c.execute("PRAGMA user_version = 5")
        db2 = Database(self.db.path)  # 重开触发 v5→v6
        repo2 = TaskRepository(db2)
        with db2.transaction() as c:
            self.assertEqual(get_user_version(c), SCHEMA_VERSION)
        self.assertEqual(repo2.list_send_logs(), logs_before)  # 日志零丢失
        after = repo2.list_all()
        self.assertEqual(len(after), 1)
        self.assertEqual(after[0]["external_task_id"], "LEGACY-V5")
        self.assertEqual(after[0]["group_name"], "历史群")
        self.assertEqual(after[0]["status"], tasks_before[0]["status"])
        self.assertEqual(after[0]["title"], "")               # 新列默认值
        self.assertEqual(after[0]["external_status"], "pending")
        self.assertIsNotNone(repo2.get_setting(API_CONFIG_KEY))
        self.assertIsNotNone(repo2.get_setting(API_TASK_GROUP_CONFIG_KEY))

    def test_reopen_idempotent(self):
        tid = self.make_task(external_task_id="IDEM-1")
        self.repo.upsert_external_meta({"task_id": tid, "external_task_id": "IDEM-1",
                                        "title": "快照"})
        meta_before = self.repo.list_external_meta()
        for _ in range(3):
            db2 = Database(self.db.path)
            repo2 = TaskRepository(db2)
            with db2.transaction() as c:
                self.assertEqual(get_user_version(c), SCHEMA_VERSION)
            self.assertEqual(repo2.list_external_meta(), meta_before)
            self.assertEqual(len(repo2.list_all()), 1)

    def test_v6_config_seed_not_overwrite(self):
        api = ApiConfigService(self.repo)
        api.save_config("https://user.example.com", "user-key")
        Database(self.db.path)  # 重开（迁移幂等，不覆盖用户配置）
        config = ApiConfigService(TaskRepository(Database(self.db.path))).get_config()
        self.assertEqual(config["base_url"], "https://user.example.com")
        self.assertEqual(config["api_key"], "user-key")

    def test_future_version_rejected(self):
        from taskpilot.migrations import SchemaVersionError
        with self.db.transaction() as c:
            c.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
        with self.assertRaises(SchemaVersionError):
            Database(self.db.path)

    def test_fresh_db_seeds_config_keys(self):
        # 新建库与升级库一致：api_config / api_task_group_config 默认键补播
        self.assertIsNotNone(self.repo.get_setting(API_CONFIG_KEY))
        self.assertIsNotNone(self.repo.get_setting(API_TASK_GROUP_CONFIG_KEY))
        with self.db.transaction() as c:
            self.assertEqual(get_user_version(c), SCHEMA_VERSION)


# ---------------------------------------------------------------- 任务展示

class DisplayTests(BaseCase):
    def test_display_name_format(self):
        self.assertEqual(task_display_name("API20261222001", "每日业务通知"),
                         "API20261222001_每日业务通知")
        self.assertEqual(task_display_name("API1", ""), "API1")
        self.assertEqual(task_display_name(None, "标题"), "")
        self.assertEqual(task_display_name("", ""), "")

    def test_search_by_external_id(self):
        self.make_task(external_task_id="API20261222001", title="每日业务通知")
        self.make_task(external_task_id="API20261222002", title="其他任务")
        rows = self.repo.search_tasks(external_keyword="API20261222001")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["external_task_id"], "API20261222001")
        rows = self.repo.search_tasks(external_keyword="每日业务")
        self.assertEqual(len(rows), 1)  # 标题也可查
        rows = self.repo.search_tasks()
        self.assertEqual(len(rows), 2)  # 无关键词不影响旧行为

    def test_sync_time_and_source_visible(self):
        svc = SyncService(self.repo, adapter=MockTaskAdapter(records=[self.record()]))
        svc.sync_now()
        row = self.repo.find_external("API20261222001")
        self.assertIsNotNone(row["synced_at"])
        self.assertEqual(row["source"], "api")
        self.assertEqual(row["external_status"], "pending")


# ---------------------------------------------------------------- GUI（offscreen）

def pump(seconds: float = 0.05):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.005)


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：GUI 测试跳过（未验证）")
class ApiSyncGuiBase(unittest.TestCase):
    NODE_WXID = "wxid_gui_api"

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "gui_api.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(self.NODE_WXID)
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            self.win = MainWindow(self.repo)
            pump(0.02)
        self.win.schedule_timer.stop()
        self.win.sync_timer.stop()
        self.win.sync.adapter = MockTaskAdapter(records=[
            {"external_task_id": "API20261222001", "title": "每日业务通知",
             "wxid": self.NODE_WXID, "group_name": "外部平台群A",
             "message": "通知内容", "scheduled_at": FUTURE, "status": "pending"}])

    def tearDown(self):
        self.win.schedule_timer.stop(); self.win.sync_timer.stop()
        self.win.scheduler_runner.stop(wait_ms=5000)
        self.win.sync_runner.stop(wait_ms=5000)
        # 收尾期间可能仍有排队的 finished 信号送达：全程桩掉弹框，避免真实模态框
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            pump(0.05)  # 先排空队列信号，再销毁窗口
            self.win.deleteLater()
            pump(0.05)
        self.tmp.cleanup()


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：GUI 测试跳过（未验证）")
class ApiConfigGuiTests(ApiSyncGuiBase):
    def test_dialog_save_and_password_echo(self):
        dlg = ApiConfigDialog(self.win, self.win.api_config, self.win.settings)
        try:
            self.assertEqual(dlg.api_key.echoMode(), QLineEdit.Password)
            dlg.base_url.setText("https://api.example.com")
            dlg.api_key.setText(SECRET_KEY)
            with patch.object(QMessageBox, "information"):
                dlg.save_config()
            config = self.win.api_config.get_config()
            self.assertEqual(config["base_url"], "https://api.example.com")
            self.assertEqual(config["api_key"], SECRET_KEY)
        finally:
            dlg.deleteLater()

    def test_dialog_test_connection_no_fake_success(self):
        dlg = ApiConfigDialog(self.win, self.win.api_config, self.win.settings)
        try:
            with patch.object(QMessageBox, "information") as info:
                dlg.test_connection()
            message = info.call_args[0][2]
            self.assertIn("尚未配置真实接口", message)
            self.assertNotIn(SECRET_KEY, message)
        finally:
            dlg.deleteLater()

    def test_dialog_clear_config(self):
        self.win.api_config.save_config("https://api.example.com", SECRET_KEY)
        dlg = ApiConfigDialog(self.win, self.win.api_config, self.win.settings)
        try:
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                dlg.clear_config()
            self.assertEqual(self.win.api_config.get_config()["api_key"], "")
        finally:
            dlg.deleteLater()

    def test_toggle_auto_sync_button(self):
        self.assertTrue(self.win.sync_timer.isActive() or
                        self.win.api_config.get_config()["auto_sync_enabled"])
        self.win.sync_timer.start()
        self.win.toggle_auto_sync()  # 暂停
        self.assertFalse(self.win.sync_timer.isActive())
        self.assertFalse(self.win.api_config.get_config()["auto_sync_enabled"])
        self.assertEqual(self.win.auto_sync_button.text(), "恢复自动同步")
        self.win.toggle_auto_sync()  # 恢复
        self.assertTrue(self.win.sync_timer.isActive())
        self.assertTrue(self.win.api_config.get_config()["auto_sync_enabled"])
        self.assertEqual(self.win.auto_sync_button.text(), "暂停自动同步")

    def test_manual_sync_still_works_when_paused(self):
        self.win.api_config.set_auto_sync_enabled(False)
        self.win.sync_timer.stop()
        with patch.object(QMessageBox, "information"):
            self.win.manual_sync()
            # 等待 GUI 回调处理完毕（而非仅任务入库），避免弹框信号在收尾时才送达
            self.assertTrue(pump_until(lambda: not self.win._manual_sync_pending))
        self.assertIsNotNone(self.repo.find_external("API20261222001"))

    def test_task_group_dialog_save(self):
        dlg = TaskGroupDialog(self.win, self.win.task_group)
        try:
            dlg.group_name.setText("默认API群")
            dlg.enabled.setChecked(True)
            with patch.object(QMessageBox, "information"):
                dlg.save()
            config = self.win.task_group.get_config()
            self.assertEqual(config["default_group_name"], "默认API群")
            self.assertTrue(config["enabled"])
            self.assertIn("映射规则缺失", dlg.resolve_label.text())
        finally:
            dlg.deleteLater()

    def test_main_table_new_columns_and_external_search(self):
        with patch.object(QMessageBox, "information"):
            self.win.manual_sync()
            # 等待 GUI 回调处理完毕（而非仅任务入库），避免弹框信号在收尾时才送达
            self.assertTrue(pump_until(lambda: not self.win._manual_sync_pending))
        self.win.refresh()
        # TP-API-001-R2 书面豁免：主表追加第13列「平台来源」（用户要求3），
        # 列数 12→13 为唯一调整；前12列列序与内容断言全部保留不动。
        self.assertEqual(self.win.table.columnCount(), 13)
        self.assertEqual(self.win.table.item(0, 0).text(),
                         str(self.repo.find_external("API20261222001")["id"]))  # 旧列序不变
        self.assertEqual(self.win.table.item(0, 8).text(), "API20261222001_每日业务通知")
        self.assertEqual(self.win.table.item(0, 9).text(), "API20261222001")
        self.assertNotEqual(self.win.table.item(0, 10).text(), "-")  # 同步时间
        self.assertEqual(self.win.table.item(0, 11).text(), "pending")
        self.assertEqual(self.win.table.item(0, 12).text(), "hnwb")  # R2 新列：平台来源
        self.win.external_search.setText("API20261222001")
        self.assertEqual(self.win.table.rowCount(), 1)
        self.win.external_search.setText("不存在的编号")
        self.assertEqual(self.win.table.rowCount(), 0)
        self.win.external_search.setText("")


def pump_until(predicate, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


if __name__ == "__main__":
    unittest.main()