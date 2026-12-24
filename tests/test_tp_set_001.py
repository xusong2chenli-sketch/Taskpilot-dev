"""TP-SET-001 系统设置与配置管理 功能测试。"""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from taskpilot.config import SYNC_INTERVAL_SECONDS
from taskpilot.database import Database
from taskpilot.migrations import SCHEMA_VERSION
from taskpilot.repository import TaskRepository
from taskpilot.services.config_service import (AUDIT_REJECTED, AUDIT_SUCCESS,
                                               ConfigService, DEFAULT_LOG_LEVEL,
                                               LOG_LEVELS)
from taskpilot.services.node_service import NodeService

NODE_WXID = "wxid_set001"


class BaseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(os.path.join(self.tmp.name, "test.db"))
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.cfg = ConfigService(self.repo, node=self.node)
        self.addCleanup(self.tmp.cleanup)


class MigrationTests(BaseCase):
    def test_schema_v8_tables_and_seed(self):
        # TP-NOTIFY-001：SCHEMA 升级到 v9（notifications 表+notify_config 键），
        # v8 的 config_change_logs/log_level 语义必须继续成立
        self.assertEqual(SCHEMA_VERSION, 9)
        with self.db.transaction() as c:
            self.assertEqual(int(c.execute("PRAGMA user_version").fetchone()[0]), 9)
            row = c.execute("SELECT name FROM sqlite_master WHERE name='config_change_logs'").fetchone()
            self.assertIsNotNone(row)
            row2 = c.execute("SELECT name FROM sqlite_master WHERE name='notifications'").fetchone()
            self.assertIsNotNone(row2)
        self.assertEqual(self.repo.get_setting("log_level"), DEFAULT_LOG_LEVEL)
        self.assertIsNotNone(self.repo.get_setting("notify_config"))

    def test_upgrade_from_v7_preserves_data(self):
        import sqlite3
        # 构造 v7 旧库：直接用当前库回退版本模拟升级路径
        with self.db.transaction() as c:
            c.execute("DROP TABLE config_change_logs")
            c.execute("DROP INDEX IF EXISTS idx_config_change_key")
            c.execute("DELETE FROM app_settings WHERE key='log_level'")
            c.execute("PRAGMA user_version = 7")
            c.execute("INSERT INTO app_settings(key,value) VALUES('probe_key','probe_val')")
        conn = sqlite3.connect(self.db.path)
        conn.row_factory = sqlite3.Row
        from taskpilot.migrations import apply_migrations
        from taskpilot.database import SCHEMA
        version = apply_migrations(conn, SCHEMA)
        conn.commit()
        conn.close()
        self.assertEqual(version, 9)  # TP-NOTIFY-001：v7→v8（审计表）→v9（通知表）逐级补齐
        self.assertEqual(self.repo.get_setting("probe_key"), "probe_val")
        self.assertEqual(self.repo.get_setting("log_level"), DEFAULT_LOG_LEVEL)
        self.assertIsNotNone(self.repo.get_setting("notify_config"))


class ValidationTests(BaseCase):
    def test_sync_interval_range(self):
        bad = self.cfg.set_sync_interval(2)
        self.assertFalse(bad["ok"])
        bad2 = self.cfg.set_sync_interval(99999)
        self.assertFalse(bad2["ok"])
        bad3 = self.cfg.set_sync_interval("abc")
        self.assertFalse(bad3["ok"])
        self.assertEqual(self.cfg.get_sync_interval(), SYNC_INTERVAL_SECONDS)
        ok = self.cfg.set_sync_interval(120)
        self.assertTrue(ok["ok"])
        self.assertEqual(self.cfg.get_sync_interval(), 120)

    def test_max_retries_range(self):
        self.assertFalse(self.cfg.set_max_retries(-1)["ok"])
        self.assertFalse(self.cfg.set_max_retries(11)["ok"])
        self.assertFalse(self.cfg.set_max_retries("x")["ok"])
        self.assertTrue(self.cfg.set_max_retries(5)["ok"])
        self.assertEqual(self.cfg.get_max_retries(), 5)

    def test_log_level_enum(self):
        self.assertFalse(self.cfg.set_log_level("VERBOSE")["ok"])
        self.assertEqual(self.cfg.get_log_level(), DEFAULT_LOG_LEVEL)
        for lv in LOG_LEVELS:
            self.assertTrue(self.cfg.set_log_level(lv.lower())["ok"])
            self.assertEqual(self.cfg.get_log_level(), lv)
        self.assertEqual(self.cfg.apply_log_level(), 40)  # ERROR

    def test_rejected_writes_are_audited(self):
        self.cfg.set_sync_interval(99999)
        rows = self.cfg.change_history("sync_interval_seconds")
        self.assertTrue(rows)
        self.assertEqual(rows[0]["result"], AUDIT_REJECTED)

    def test_corrupt_log_level_falls_back(self):
        self.repo.set_setting("log_level", "garbage")
        self.assertEqual(self.cfg.get_log_level(), DEFAULT_LOG_LEVEL)


class NodeConfigTests(BaseCase):
    def test_empty_wxid_rejected(self):
        self.assertFalse(self.cfg.set_node_wxid("")["ok"])
        self.assertFalse(self.cfg.set_node_wxid("   ")["ok"])
        info = self.cfg.get_node_wxid()
        self.assertEqual(info["state"], "unconfigured")

    def test_configure_and_audit(self):
        ok = self.cfg.set_node_wxid(NODE_WXID, display_name="测试节点")
        self.assertTrue(ok["ok"])
        self.assertEqual(self.cfg.get_node_wxid()["wxid"], NODE_WXID)
        rows = self.cfg.change_history("node_wxid")
        self.assertEqual(rows[0]["result"], AUDIT_SUCCESS)
        self.assertEqual(rows[0]["category"], "node")


class PlatformMaskTests(BaseCase):
    SECRET = "sk-SET001-PLAINTEXT-LEAKCHECK-9f8e7d6c"

    def test_key_masked_never_plaintext(self):
        res = self.cfg.set_platform("hnwb", base_url="https://www.hnwb.net/openapi",
                                    api_key=self.SECRET)
        # DPAPI 不可用环境会 fail closed 拒绝保存——两种结果都必须无明文
        info = self.cfg.get_platform("hnwb")
        self.assertNotIn(self.SECRET, str(info))
        audit = str(self.cfg.change_history("api_config:hnwb"))
        self.assertNotIn(self.SECRET, audit)
        if res.get("ok"):
            self.assertTrue(info["has_key"])
            self.assertIn("****", info["api_key_masked"])
        else:
            self.assertIn("安全存储", res["error"])

    def test_invalid_url_rejected(self):
        res = self.cfg.set_platform("hnwb", base_url="ftp://bad", api_key=None)
        self.assertFalse(res["ok"])
        self.assertIn("地址非法", res["error"])
        self.assertFalse(self.cfg.set_platform("unknown", base_url="", api_key=None)["ok"])

    def test_unset_key_keeps_previous(self):
        r1 = self.cfg.set_platform("sxjob", base_url="https://www.sxjob.net/openapi",
                                   api_key=self.SECRET)
        if not r1.get("ok"):
            self.skipTest("DPAPI 不可用，无法验证沿用逻辑")
        r2 = self.cfg.set_platform("sxjob", base_url="https://www.sxjob.net/openapi")
        self.assertTrue(r2["ok"])
        self.assertTrue(self.cfg.get_platform("sxjob")["has_key"])


class EnforceAndDefaultsTests(BaseCase):
    def test_enforce_toggle_audited(self):
        self.assertFalse(self.cfg.get_enforce_license())
        self.assertTrue(self.cfg.set_enforce_license(True)["ok"])
        self.assertTrue(self.cfg.get_enforce_license())
        rows = self.cfg.change_history("enforce_license_gate")
        self.assertEqual(rows[0]["detail"], "授权强制校验开关已开启")

    def test_reset_defaults(self):
        self.cfg.set_sync_interval(600)
        self.cfg.set_max_retries(9)
        self.cfg.set_log_level("DEBUG")
        self.cfg.set_enforce_license(True)
        res = self.cfg.reset_defaults()
        self.assertTrue(res["ok"])
        self.assertEqual(self.cfg.get_sync_interval(), SYNC_INTERVAL_SECONDS)
        self.assertEqual(self.cfg.get_max_retries(), 3)
        self.assertEqual(self.cfg.get_log_level(), DEFAULT_LOG_LEVEL)
        self.assertFalse(self.cfg.get_enforce_license())

    def test_reset_does_not_touch_node_and_key(self):
        self.cfg.set_node_wxid(NODE_WXID)
        self.cfg.reset_defaults()
        self.assertEqual(self.cfg.get_node_wxid()["wxid"], NODE_WXID)


class ValidateRuntimeTests(BaseCase):
    def test_unconfigured_node_blocks(self):
        res = self.cfg.validate_runtime()
        self.assertFalse(res["allowed"])
        self.assertIn("节点", res["reasons"][0])

    def test_configured_node_allows(self):
        self.cfg.set_node_wxid(NODE_WXID)
        res = self.cfg.validate_runtime()
        self.assertTrue(res["allowed"])

    def test_enforce_unlicensed_blocks(self):
        self.cfg.set_node_wxid(NODE_WXID)
        self.cfg.set_enforce_license(True)
        res = self.cfg.validate_runtime()
        self.assertFalse(res["allowed"])
        joined = "；".join(res["reasons"])
        self.assertIn("授权", joined)

    def test_enforce_off_allows_even_unlicensed(self):
        self.cfg.set_node_wxid(NODE_WXID)
        self.cfg.set_enforce_license(False)
        self.assertTrue(self.cfg.validate_runtime()["allowed"])


class AuditIntegrityTests(BaseCase):
    def test_audit_append_only_and_masked(self):
        self.cfg.set_sync_interval(100)
        self.cfg.set_sync_interval(200)
        rows = self.cfg.change_history("sync_interval_seconds")
        self.assertGreaterEqual(len(rows), 2)
        with self.db.transaction() as c:
            total = int(c.execute("SELECT COUNT(*) FROM config_change_logs").fetchone()[0])
        self.assertEqual(total, len(rows))
        # 时间倒序（最新在前）
        self.assertGreaterEqual(rows[0]["id"], rows[1]["id"])

    def test_history_limit(self):
        for i in range(5, 30, 5):
            self.cfg.set_sync_interval(i * 10)
        self.assertEqual(len(self.cfg.change_history(limit=3)), 3)


if __name__ == "__main__":
    unittest.main()
