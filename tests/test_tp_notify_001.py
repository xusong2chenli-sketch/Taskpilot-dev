"""TP-NOTIFY-001 通知机制功能测试（总路线 §84-87）。

覆盖：五类事件→通知映射、中间态不打扰、总开关/渠道开关/分类开关、重复抑制
合并、每分类限频、脱敏（正文不含密钥）、托盘渠道组合、配置持久化往返与损坏
回退、非法值钳制、poll/已读三态流转、授权到期预警与同日去重、多类型订阅
唯一键回归（防 EventBus 覆盖 bug）、通知异常不影响总线其他订阅方与业务、
端到端（SyncService 故障→sync_error 通知落库）。全部本地测试，无真实外呼。
"""
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from taskpilot.database import Database
from taskpilot.repository import TaskRepository
from taskpilot.services.event_bus import (
    EventBus, EVENT_LICENSE_STATE_CHANGED, EVENT_SYSTEM_ERROR,
    EVENT_TASK_SEND_RESULT, EVENT_TASK_STATUS_CHANGED, EVENT_TASK_SYNC_FAILED,
)
from taskpilot.services.node_service import NodeService
from taskpilot.services.notify_service import (
    CONFIG_KEY, CAT_LICENSE_REMINDER, CAT_REVIEW_PENDING, CAT_SEND_FAILED,
    CAT_SEND_SUCCESS, CAT_SYNC_ERROR, CAT_SYSTEM_ERROR, DEFAULT_CONFIG,
    NotificationService, merge_config,
)

NOW = datetime(2026, 12, 24, 10, 0, 0)
NODE_WXID = "wx_nf001_node"
SECRET_KEY_MARK = "sk-nf001-SECRET-9876543210"
FUTURE = "2099-01-01T09:00:00"


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


class NotifyBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "nf.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(NODE_WXID)
        self.bus = EventBus()
        self.svc = NotificationService(self.repo, clock=lambda: NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self):
        with self.db.transaction() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM notifications ORDER BY id").fetchall()]

    def publish(self, event_type, payload):
        self.svc.subscribe(self.bus)
        delivered, dropped = self.bus.publish_simple(event_type, "test", payload)
        self.assertEqual(delivered, 1, dropped)


class EventMappingTests(NotifyBase):
    def test_sync_failed_creates_sync_error(self):
        self.publish(EVENT_TASK_SYNC_FAILED,
                     {"failed": 2, "inserted": 1, "simulated": True,
                      "errors": [{"kind": "network", "reason": "超时"}]})
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["category"], CAT_SYNC_ERROR)
        self.assertEqual(rows[0]["event_level"], "error")
        self.assertIn("模拟数据源", rows[0]["body"])

    def test_send_success_marks_simulated(self):
        self.publish(EVENT_TASK_SEND_RESULT,
                     {"task_id": 7, "send_status": "simulated", "simulated": True,
                      "success": True, "attempt": 1})
        rows = self.rows()
        self.assertEqual(rows[0]["category"], CAT_SEND_SUCCESS)
        self.assertIn("模拟", rows[0]["body"])
        self.assertIn("不代表真实发送", rows[0]["body"])
        self.assertNotIn("system_tray", json.loads(rows[0]["channels"]))  # 成功不弹托盘

    def test_send_failed_creates_notify(self):
        self.publish(EVENT_TASK_SEND_RESULT,
                     {"task_id": 8, "send_status": "failed", "simulated": True,
                      "success": False, "detail": "接口超时", "attempt": 3})
        rows = self.rows()
        self.assertEqual(rows[0]["category"], CAT_SEND_FAILED)
        self.assertIn("第 3 次", rows[0]["body"])
        self.assertIn("system_tray", json.loads(rows[0]["channels"]))

    def test_retry_wait_not_notified(self):
        self.publish(EVENT_TASK_SEND_RESULT,
                     {"task_id": 9, "send_status": "retry_wait", "attempt": 2})
        self.assertEqual(self.rows(), [])

    def test_status_changed_review_only(self):
        self.assertEqual(self.svc.handle_event({
            "event_type": EVENT_TASK_STATUS_CHANGED,
            "payload": {"task_id": 5, "status": "completed"}}), None)
        nid = self.svc.handle_event({
            "event_type": EVENT_TASK_STATUS_CHANGED,
            "payload": {"task_id": 5, "status": "needs_review"}})
        self.assertIsNotNone(nid)
        rows = self.rows()
        self.assertEqual(rows[0]["category"], CAT_REVIEW_PENDING)
        self.assertEqual(rows[0]["event_level"], "warn")

    def test_license_state_change_maps(self):
        self.assertEqual(self.svc.handle_event({
            "event_type": EVENT_LICENSE_STATE_CHANGED,
            "payload": {"old": "license_expired", "new": "ok"}}), None)  # 恢复正常不打扰
        nid = self.svc.handle_event({
            "event_type": EVENT_LICENSE_STATE_CHANGED,
            "payload": {"old": "ok", "new": "license_expired"}})
        self.assertIsNotNone(nid)
        self.assertEqual(self.rows()[0]["category"], CAT_LICENSE_REMINDER)

    def test_system_error_maps(self):
        self.publish(EVENT_SYSTEM_ERROR, {"where": "run_due.node_gate", "reason": "节点未配置"})
        rows = self.rows()
        self.assertEqual(rows[0]["category"], CAT_SYSTEM_ERROR)
        self.assertIn("run_due.node_gate", rows[0]["title"])

    def test_unknown_event_ignored(self):
        self.assertEqual(self.svc.handle_event({
            "event_type": "task.sync.completed", "payload": {}}), None)
        self.assertEqual(self.rows(), [])


class SwitchTests(NotifyBase):
    def test_disabled_master_switch(self):
        self.svc.update_config({"enabled": False})
        self.assertEqual(self.svc.handle_event({
            "event_type": EVENT_SYSTEM_ERROR, "payload": {"where": "x"}}), None)
        self.assertEqual(self.rows(), [])

    def test_in_app_channel_off_no_persist(self):
        self.svc.update_config({"channels": {"in_app": False}})
        self.assertEqual(self.svc.handle_event({
            "event_type": EVENT_SYSTEM_ERROR, "payload": {"where": "x"}}), None)
        self.assertEqual(self.rows(), [])

    def test_category_disabled(self):
        self.svc.update_config({"categories": {CAT_SYNC_ERROR: {"enabled": False}}})
        self.assertEqual(self.svc.handle_event({
            "event_type": EVENT_TASK_SYNC_FAILED, "payload": {"failed": 1}}), None)
        self.assertEqual(self.rows(), [])


class SuppressRateTests(NotifyBase):
    def test_duplicate_suppressed_merged(self):
        ev = {"event_type": EVENT_SYSTEM_ERROR, "payload": {"where": "same"}}
        id1 = self.svc.handle_event(ev)
        id2 = self.svc.handle_event(ev)
        self.assertEqual(id1, id2)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["suppress_count"], 1)

    def test_rate_limit_drops(self):
        self.svc.update_config({"rate_limit_per_minute": 2})
        base = self.clock_shift()
        ids = [self.svc.handle_event({"event_type": EVENT_TASK_SEND_RESULT,
                "payload": {"task_id": 100 + i, "send_status": "failed",
                            "detail": "x%d" % i, "attempt": 1}}) for i in range(3)]
        self.assertIsNotNone(ids[0])
        self.assertIsNotNone(ids[1])
        self.assertIsNone(ids[2])  # 第 3 条超上限丢弃
        self.assertEqual(len(self.rows()), 2)
        del base

    def clock_shift(self):
        # 三条 dedup_key 不同（task_id 不同）不会被抑制，只测限频
        return NOW


class SanitizeTests(NotifyBase):
    def test_secret_not_in_body(self):
        self.publish(EVENT_TASK_SYNC_FAILED,
                     {"failed": 1, "simulated": True,
                      "errors": [{"kind": "http", "reason": "请求失败 api_key=" + SECRET_KEY_MARK}]})
        blob = json.dumps(self.rows(), ensure_ascii=False)
        self.assertNotIn(SECRET_KEY_MARK, blob)

    def test_body_truncated(self):
        self.svc.handle_event({"event_type": EVENT_SYSTEM_ERROR,
                               "payload": {"where": "w", "reason": "长" * 500}})
        self.assertLessEqual(len(self.rows()[0]["body"]), 200)


class ConfigTests(NotifyBase):
    def test_update_config_roundtrip(self):
        self.svc.update_config({"suppress_window_seconds": 600,
                                "license_reminder_days": 3,
                                "categories": {CAT_SEND_FAILED: {"tray": False}}})
        cfg = self.svc.get_config()
        self.assertEqual(cfg["suppress_window_seconds"], 600)
        self.assertEqual(cfg["license_reminder_days"], 3)
        self.assertFalse(cfg["categories"][CAT_SEND_FAILED]["tray"])
        stored = json.loads(self.repo.get_setting(CONFIG_KEY))
        self.assertEqual(stored["suppress_window_seconds"], 600)

    def test_corrupted_config_falls_back(self):
        self.repo.set_setting(CONFIG_KEY, "{不是 JSON")
        cfg = self.svc.get_config()
        self.assertEqual(cfg["suppress_window_seconds"],
                         DEFAULT_CONFIG["suppress_window_seconds"])

    def test_merge_clamps_illegal(self):
        cfg = merge_config({"rate_limit_per_minute": 999, "suppress_window_seconds": -5,
                            "license_reminder_days": "abc"})
        self.assertEqual(cfg["rate_limit_per_minute"], 60)
        self.assertEqual(cfg["suppress_window_seconds"], 30)
        self.assertEqual(cfg["license_reminder_days"], 7)


class ReadFlowTests(NotifyBase):
    def _make_two(self):
        self.svc.handle_event({"event_type": EVENT_SYSTEM_ERROR, "payload": {"where": "a"}})
        self.svc.handle_event({"event_type": EVENT_TASK_SYNC_FAILED, "payload": {"failed": 1}})

    def test_poll_marks_shown(self):
        self._make_two()
        self.assertEqual(self.svc.unread_count(), 2)
        rows = self.svc.poll_pending()
        self.assertEqual(len(rows), 2)
        self.assertEqual(self.rows()[0]["status"], "shown")  # 弹出≠已读
        self.assertEqual(self.svc.unread_count(), 2)

    def test_mark_all_read(self):
        self._make_two()
        self.svc.poll_pending()
        self.assertEqual(self.svc.mark_all_read(), 2)
        self.assertEqual(self.svc.unread_count(), 0)
        self.assertEqual(self.svc.poll_pending(), [])

    def test_recent_channels_parsed(self):
        self._make_two()
        rows = self.svc.recent(10)
        self.assertEqual(len(rows), 2)
        self.assertIsInstance(rows[0]["channels"], list)


class LicenseReminderTests(NotifyBase):
    def test_expiring_creates_one_per_day(self):
        st = {"licensed": True, "reason": "ok",
              "expires_at": iso(NOW + timedelta(days=3))}
        self.assertEqual(self.svc.check_license_reminder(st), 1)
        self.assertEqual(self.svc.check_license_reminder(st), 0)  # 同日去重
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertIn("授权即将到期", rows[0]["title"])

    def test_far_expiry_no_notify(self):
        self.assertEqual(self.svc.check_license_reminder(
            {"licensed": True, "reason": "ok",
             "expires_at": iso(NOW + timedelta(days=60))}), 0)
        self.assertEqual(self.rows(), [])

    def test_expired_and_malformed(self):
        self.assertEqual(self.svc.check_license_reminder(
            {"licensed": False, "reason": "license_expired",
             "expires_at": iso(NOW - timedelta(days=1))}), 0)
        self.assertEqual(self.svc.check_license_reminder(
            {"licensed": True, "reason": "ok", "expires_at": "乱码"}), 0)
        self.assertEqual(self.svc.check_license_reminder(None), 0)
        self.assertEqual(self.rows(), [])


class IsolationTests(NotifyBase):
    def test_five_event_types_all_delivered(self):
        # 回归：EventBus 以 subscriber_id 为键，多类型订阅必须唯一键（否则只剩最后一个）
        self.svc.subscribe(self.bus)
        for et, payload in (
            (EVENT_TASK_SYNC_FAILED, {"failed": 1}),
            (EVENT_TASK_SEND_RESULT, {"task_id": 1, "send_status": "failed", "detail": "x", "attempt": 1}),
            (EVENT_TASK_STATUS_CHANGED, {"task_id": 2, "status": "needs_review"}),
            (EVENT_LICENSE_STATE_CHANGED, {"old": "ok", "new": "license_expired"}),
            (EVENT_SYSTEM_ERROR, {"where": "w"}),
        ):
            delivered, dropped = self.bus.publish_simple(et, "test", payload)
            self.assertEqual(delivered, 1, "%s dropped: %s" % (et, dropped))
        cats = {r["category"] for r in self.rows()}
        self.assertEqual(cats, {CAT_SYNC_ERROR, CAT_SEND_FAILED, CAT_REVIEW_PENDING,
                                CAT_LICENSE_REMINDER, CAT_SYSTEM_ERROR})

    def test_notify_failure_does_not_break_bus(self):
        class BadRepo:
            class db:  # noqa: N801 —— 事务即炸
                @staticmethod
                def transaction():
                    raise RuntimeError("库炸了")
            @staticmethod
            def get_setting(key):
                raise RuntimeError("读炸了")
        bad = NotificationService(BadRepo(), clock=lambda: NOW)
        bad.subscribe(self.bus, subscriber_id="bad")
        col = []
        self.bus.subscribe(EVENT_SYSTEM_ERROR, lambda e: col.append(e),
                           subscriber_id="ok")
        delivered, dropped = self.bus.publish_simple(EVENT_SYSTEM_ERROR, "t",
                                                     {"where": "boom"})
        self.assertEqual(delivered, 2)  # 两个订阅方均被调用（异常方计入交付、异常隔离）
        self.assertEqual(len(col), 1)   # 好订阅方照常收到

    def test_no_bus_no_subscription(self):
        svc = NotificationService(self.repo, clock=lambda: NOW)  # bus=None 不订阅
        self.bus.subscribe(EVENT_SYSTEM_ERROR, lambda e: None, subscriber_id="x")
        delivered, _ = self.bus.publish_simple(EVENT_SYSTEM_ERROR, "t", {"where": "w"})
        self.assertEqual(delivered, 1)
        self.assertEqual(svc.rows() if hasattr(svc, "rows") else self.rows(), [])


class EndToEndTests(NotifyBase):
    def test_sync_failure_end_to_end(self):
        from taskpilot.services.sync_service import SyncService

        class BadAdapter:
            simulated = True
            supports_incremental = False

            def fetch_tasks(self, updated_since=None):
                raise RuntimeError("网络断了 api_key=" + SECRET_KEY_MARK)

        self.svc.subscribe(self.bus)
        sync = SyncService(self.repo, adapter=BadAdapter(),
                           node_service=self.node, events=self.bus)
        result = sync.sync_now()
        self.assertEqual(result["failed"], 1)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["category"], CAT_SYNC_ERROR)
        blob = json.dumps(rows, ensure_ascii=False)
        self.assertNotIn(SECRET_KEY_MARK, blob)  # 端到端仍脱敏

    def test_schema_v9_has_notifications_table(self):
        from taskpilot.migrations import SCHEMA_VERSION
        self.assertGreaterEqual(SCHEMA_VERSION, 9)
        with self.db.transaction() as conn:
            cols = [r["name"] for r in conn.execute(
                "PRAGMA table_info(notifications)").fetchall()]
        for c in ("id", "category", "title", "body", "dedup_key", "channels",
                  "status", "suppress_count", "created_at", "shown_at", "extra",
                  "event_level"):
            self.assertIn(c, cols)

    def test_notify_config_default_seeded(self):
        raw = self.repo.get_setting(CONFIG_KEY)
        self.assertIsNotNone(raw)
        cfg = json.loads(raw)
        self.assertTrue(cfg["enabled"])


if __name__ == "__main__":
    unittest.main()
