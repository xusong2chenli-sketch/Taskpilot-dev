"""TP-CALLBACK-001 内部事件/回调契约功能测试（总路线 §79-82）。

覆盖（事件契约 §5）：订阅/退订、错误隔离、防重复触发（幂等）、乱序版本、
载荷脱敏、重入保护、sync 发布口径、调度逐任务状态/发送结果口径、门控
system.error、授权迁移才发布、模拟 Webhook 转发层重试与落 pending、
回调异常不回滚任务事务。全部本地测试，无真实外呼。
"""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from taskpilot.database import Database
from taskpilot.models import SendResult, Task
from taskpilot.repository import TaskRepository
from taskpilot.services.account_service import AccountRepository, AccountService
from taskpilot.services.event_bus import (
    EventBus, WebhookForwarder, publish_license_state_change,
    EVENT_TASK_SYNC_COMPLETED, EVENT_TASK_SYNC_FAILED, EVENT_TASK_STATUS_CHANGED,
    EVENT_TASK_SEND_RESULT, EVENT_LICENSE_STATE_CHANGED, EVENT_SYSTEM_ERROR,
)
from taskpilot.services.node_service import NodeService
from taskpilot.services.scheduler import SCHEDULED_AT_FORMAT, TaskScheduler
from taskpilot.services.settings_service import SettingsService
from taskpilot.services.sync_service import SyncService

NOW = datetime(2026, 12, 21, 10, 0, 0)
PAST = "2020-01-01T00:00:00"
FUTURE = "2099-01-01T09:00:00"
NODE_WXID = "wx_cb001_node"
SECRET_KEY_MARK = "sk-cb001-SECRET-9876543210"


def fmt(dt: datetime) -> str:
    return dt.strftime(SCHEDULED_AT_FORMAT)


class Collector:
    """记录收到的事件；raise_on 命中的 event_type 抛异常（错误隔离测试）。"""

    def __init__(self, name="collector", raise_on=None):
        self.name = name
        self.events = []
        self.raise_on = set(raise_on or [])

    def __call__(self, event):
        self.events.append(event)
        if event.get("event_type") in self.raise_on:
            raise RuntimeError(f"{self.name} 故意失败 api_key={SECRET_KEY_MARK}")

    @property
    def types(self):
        return [e["event_type"] for e in self.events]


class BusBase(unittest.TestCase):
    def setUp(self):
        self.bus = EventBus()


class SubscribeTests(BusBase):
    def test_subscribe_publish_unsubscribe(self):
        col = Collector()
        sid = self.bus.subscribe(EVENT_TASK_SYNC_COMPLETED, col)
        self.bus.publish_simple(EVENT_TASK_SYNC_COMPLETED, "t", {"a": 1})
        self.assertEqual(len(col.events), 1)
        self.assertEqual(col.events[0]["payload"]["a"], 1)
        self.assertTrue(self.bus.unsubscribe(sid))
        self.bus.publish_simple(EVENT_TASK_SYNC_COMPLETED, "t", {"a": 2})
        self.assertEqual(len(col.events), 1)  # 退订后不再收到
        self.assertFalse(self.bus.unsubscribe(sid))  # 重复退订幂等

    def test_wildcard_and_type_filter(self):
        star = Collector("star")
        only = Collector("only")
        self.bus.subscribe("*", star)
        self.bus.subscribe(EVENT_SYSTEM_ERROR, only)
        self.bus.publish_simple(EVENT_SYSTEM_ERROR, "t", {})
        self.bus.publish_simple(EVENT_TASK_STATUS_CHANGED, "t", {})
        self.assertEqual(star.types, [EVENT_SYSTEM_ERROR, EVENT_TASK_STATUS_CHANGED])
        self.assertEqual(only.types, [EVENT_SYSTEM_ERROR])

    def test_invalid_args_rejected(self):
        with self.assertRaises(ValueError):
            self.bus.subscribe("", lambda e: None)
        with self.assertRaises(ValueError):
            self.bus.subscribe("x", "not-callable")


class IsolationTests(BusBase):
    def test_bad_subscriber_isolated(self):
        bad = Collector("bad", raise_on=["demo.e"])
        good = Collector("good")
        self.bus.subscribe("demo.e", bad)
        self.bus.subscribe("demo.e", good)
        delivered, dropped = self.bus.publish_simple("demo.e", "t", {})
        self.assertEqual(delivered, 1)  # 只有 good 计入
        self.assertEqual(dropped, "")
        self.assertEqual(len(good.events), 1)
        self.assertEqual(len(bad.events), 1)  # 异常前已收到
        err = self.bus.last_error
        self.assertIsNotNone(err)
        self.assertNotIn(SECRET_KEY_MARK, err["reason"])  # 异常记录已脱敏

    def test_reentry_guard_no_loop(self):
        received = []

        def recursive(event):
            received.append(event["event_version"])
            self.bus.publish_simple("loop.e", "t", {"why": "重入测试"})

        self.bus.subscribe("loop.e", recursive)
        self.bus.publish_simple("loop.e", "t", {})
        # 深度上限 3：最多 outer + 2 层内嵌，绝不死循环
        self.assertLessEqual(len(received), 3)


class IdempotencyTests(BusBase):
    def test_duplicate_event_id_dropped(self):
        col = Collector()
        self.bus.subscribe("dup.e", col)
        ev = self.bus.make_event("dup.e", "t", {"x": 1})
        first = self.bus.publish(ev)
        second = self.bus.publish(dict(ev))
        self.assertEqual(first, (1, ""))
        self.assertEqual(second, (0, "duplicate"))
        self.assertEqual(len(col.events), 1)

    def test_invalid_event_rejected(self):
        self.assertEqual(self.bus.publish(None), (0, "invalid_event"))
        self.assertEqual(self.bus.publish({"event_type": "x"}), (0, "invalid_event"))

    def test_version_monotonic(self):
        e1 = self.bus.make_event("v.e", "t", {})
        e2 = self.bus.make_event("v.e", "t", {})
        self.assertGreater(e2["event_version"], e1["event_version"])
        self.assertEqual(self.bus.last_version, e2["event_version"])


class RedactionTests(BusBase):
    def test_payload_sanitized_on_make(self):
        col = Collector()
        self.bus.subscribe("sec.e", col)
        self.bus.publish_simple("sec.e", "t", {
            "api_key": SECRET_KEY_MARK,
            "password": "p@ssw0rd-cb001",
            "nested": {"Authorization": "Bearer abc123", "keep": "正常字段"},
        })
        blob = str(col.events[0])
        self.assertNotIn(SECRET_KEY_MARK, blob)
        self.assertNotIn("p@ssw0rd-cb001", blob)
        self.assertIn("正常字段", blob)

    def test_manual_event_payload_sanitized(self):
        col = Collector()
        self.bus.subscribe("sec2.e", col)
        self.bus.publish({"event_id": "manual-1", "event_type": "sec2.e",
                          "payload": {"api_key": SECRET_KEY_MARK,
                                      "note": f"连接失败 api_key={SECRET_KEY_MARK}"}})
        blob = str(col.events[0])
        self.assertNotIn(SECRET_KEY_MARK, blob)  # 键剔除＋值文本双层脱敏


class SyncEmitTests(unittest.TestCase):
    class StubAdapter:
        simulated = True
        supports_incremental = False

        def __init__(self, records=None, raise_exc=False):
            self.records = records if records is not None else []
            self.raise_exc = raise_exc

        def fetch_tasks(self, updated_since=None):
            if self.raise_exc:
                raise RuntimeError("网络断了 api_key=" + SECRET_KEY_MARK)
            return list(self.records)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "cb.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(NODE_WXID)
        self.bus = EventBus()
        self.col = Collector()
        self.bus.subscribe("*", self.col)

    def tearDown(self):
        self.tmp.cleanup()

    def _record(self, ext="CB-1"):
        return {"external_task_id": ext, "title": "通知标题", "wxid": NODE_WXID,
                "group_name": "外部平台群A", "message": "通知内容",
                "scheduled_at": FUTURE, "status": "pending"}

    def test_completed_event(self):
        svc = SyncService(self.repo, adapter=self.StubAdapter([self._record()]),
                          node_service=self.node, events=self.bus)
        result = svc.sync_now()
        self.assertEqual(result["inserted"], 1)
        self.assertIn(EVENT_TASK_SYNC_COMPLETED, self.col.types)
        payload = self.col.events[-1]["payload"]
        self.assertEqual(payload["inserted"], 1)
        self.assertTrue(payload["simulated"])  # 模拟适配器必须如实标注

    def test_failed_event_with_redacted_reason(self):
        svc = SyncService(self.repo, adapter=self.StubAdapter(raise_exc=True),
                          node_service=self.node, events=self.bus)
        result = svc.sync_now()
        self.assertEqual(result["failed"], 1)
        self.assertIn(EVENT_TASK_SYNC_FAILED, self.col.types)
        blob = str(self.col.events[-1])
        self.assertNotIn(SECRET_KEY_MARK, blob)  # 失败原因入事件前已脱敏

    def test_busy_not_emitted(self):
        svc = SyncService(self.repo, adapter=self.StubAdapter([self._record()]),
                          node_service=self.node, events=self.bus)
        svc._sync_lock.acquire()
        try:
            result = svc.sync_now()
        finally:
            svc._sync_lock.release()
        self.assertTrue(result.get("busy"))
        self.assertEqual(self.col.types, [])  # 互斥跳过不发事件

    def test_no_bus_zero_change(self):
        svc = SyncService(self.repo, adapter=self.StubAdapter([self._record()]),
                          node_service=self.node)
        self.assertIsNone(svc.events)
        result = svc.sync_now()
        self.assertEqual(result["inserted"], 1)  # 未注入总线行为与历史版本一致

    def test_callback_failure_does_not_break_sync(self):
        bad = Collector("bad", raise_on=[EVENT_TASK_SYNC_COMPLETED])
        self.bus.subscribe("*", bad)
        svc = SyncService(self.repo, adapter=self.StubAdapter([self._record()]),
                          node_service=self.node, events=self.bus)
        result = svc.sync_now()  # 订阅方抛异常
        self.assertEqual(result["inserted"], 1)  # 同步结果不受影响
        rows = self.repo.list_all()
        self.assertTrue(rows)  # 任务确已入库（回调异常未回滚同步事务）
        self.assertEqual(rows[0]["external_task_id"], "CB-1")


class OkSender:
    def send(self, wxid, group_name, message):
        return SendResult(success=True, detail="模拟发送OK", simulated=True)


class ExplodingSender:
    def send(self, wxid, group_name, message):
        raise RuntimeError("发送器炸了 api_key=" + SECRET_KEY_MARK)


class SchedBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "sched.db")
        self.repo = TaskRepository(self.db)
        self.settings = SettingsService(self.repo)
        self.accounts = AccountService(AccountRepository(self.db))
        self.node = NodeService(self.db, accounts=self.accounts)
        self.node.configure(NODE_WXID)
        self.bus = EventBus()
        self.col = Collector()
        self.bus.subscribe("*", self.col)

    def tearDown(self):
        self.tmp.cleanup()

    def make_task(self, **kw):
        defaults = dict(wxid=NODE_WXID, group_name="群", message="内容", scheduled_at=PAST)
        defaults.update(kw)
        return self.repo.create(Task(**defaults))

    def make_sched(self, sender=None):
        return TaskScheduler(self.repo, sender=sender or OkSender(),
                             account_service=self.accounts, settings=self.settings,
                             node_service=self.node, events=self.bus)


class SchedulerEmitTests(SchedBase):
    def test_status_changed_and_send_result(self):
        tid = self.make_task()
        outcomes = self.make_sched().run_due(now=NOW)
        self.assertEqual(len(outcomes), 1)
        self.assertIn(EVENT_TASK_STATUS_CHANGED, self.col.types)
        self.assertIn(EVENT_TASK_SEND_RESULT, self.col.types)
        sc = [e for e in self.col.events if e["event_type"] == EVENT_TASK_STATUS_CHANGED][0]
        self.assertEqual(sc["payload"]["task_id"], tid)
        self.assertEqual(sc["payload"]["status"], "simulated")
        self.assertTrue(sc["payload"]["simulated"])  # 模拟发送不得冒充真实
        sr = [e for e in self.col.events if e["event_type"] == EVENT_TASK_SEND_RESULT][0]
        self.assertEqual(sr["payload"]["send_status"], "simulated")

    def test_intercepted_has_no_send_result(self):
        self.make_task(wxid="")  # 空 wxid 拦截：未进入发送环节
        outcomes = self.make_sched().run_due(now=NOW)
        self.assertEqual(outcomes[0]["status"], "intercepted")
        self.assertIn(EVENT_TASK_STATUS_CHANGED, self.col.types)
        self.assertNotIn(EVENT_TASK_SEND_RESULT, self.col.types)

    def test_sender_exception_emits_send_result_needs_review(self):
        self.make_task()
        self.make_sched(sender=ExplodingSender()).run_due(now=NOW)
        self.assertIn(EVENT_TASK_STATUS_CHANGED, self.col.types)
        self.assertIn(EVENT_TASK_SEND_RESULT, self.col.types)
        blob = str(self.col.events)
        self.assertNotIn(SECRET_KEY_MARK, blob)  # 异常消息进事件前已脱敏
        self.assertEqual(self.repo.list_all()[0]["status"], "needs_review")

    def test_node_gate_system_error(self):
        class InactiveNode:  # 节点未激活桩（新 NodeService 读同一库会拿到已配置节点）
            def is_active(self):
                return False

            def get_node(self):
                return {"state": "unconfigured"}

        sched = TaskScheduler(self.repo, sender=OkSender(), account_service=self.accounts,
                              settings=self.settings, node_service=InactiveNode(), events=self.bus)
        self.make_task()
        self.assertEqual(sched.run_due(now=NOW), [])
        errs = [e for e in self.col.events if e["event_type"] == EVENT_SYSTEM_ERROR]
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["payload"]["where"], "run_due.node_gate")

    def test_license_gate_system_error(self):
        class FakeSettings:
            def get_enforce_license(self):
                return True

        class FakeLicense:
            def status(self, persist=True):
                return {"licensed": False, "reason": "未激活"}

        sched = TaskScheduler(self.repo, sender=OkSender(), account_service=self.accounts,
                              settings=FakeSettings(), node_service=self.node,
                              license_service=FakeLicense(), events=self.bus)
        self.assertEqual(sched.run_due(now=NOW), [])
        errs = [e for e in self.col.events if e["event_type"] == EVENT_SYSTEM_ERROR]
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["payload"]["where"], "run_due.license_gate")
        self.assertIn("未激活", errs[0]["payload"]["reason"])

    def test_callback_exception_does_not_break_tasks(self):
        bad = Collector("bad", raise_on=[EVENT_TASK_STATUS_CHANGED, EVENT_TASK_SEND_RESULT])
        self.bus.subscribe("*", bad)
        tid = self.make_task()
        outcomes = self.make_sched().run_due(now=NOW)
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(self.repo.get(tid)["status"], "simulated")  # 事务未回滚

    def test_no_bus_zero_change(self):
        sched = TaskScheduler(self.repo, sender=OkSender(), account_service=self.accounts,
                              settings=self.settings, node_service=self.node)
        tid = self.make_task()
        outcomes = sched.run_due(now=NOW)
        self.assertEqual(outcomes[0]["status"], "simulated")
        self.assertEqual(self.repo.get(tid)["status"], "simulated")


class LicenseEmitTests(BusBase):
    def test_only_on_change(self):
        col = Collector()
        self.bus.subscribe(EVENT_LICENSE_STATE_CHANGED, col)
        self.assertIsNone(publish_license_state_change(self.bus, "active", "active"))
        self.assertIsNone(publish_license_state_change(None, "a", "b"))
        publish_license_state_change(self.bus, "inactive", "active")
        publish_license_state_change(self.bus, "active", "active")  # 无迁移不发（轮询不刷屏）
        self.assertEqual(len(col.events), 1)
        self.assertEqual(col.events[0]["payload"], {"old": "inactive", "new": "active"})


class ForwarderTests(unittest.TestCase):
    def test_retry_then_delivered(self):
        calls = []

        def sink(ev):
            calls.append(1)
            if len(calls) < 3:
                raise RuntimeError("临时故障")

        fwd = WebhookForwarder(sink=sink, max_retries=3, backoff=0.0)
        result = fwd.forward({"event_id": "w1", "event_type": "x", "payload": {}})
        self.assertEqual(result, "delivered")
        self.assertEqual(len(calls), 3)
        self.assertEqual(fwd.sent, ["w1"])
        self.assertTrue(fwd.simulated)  # 模拟层必须自标 simulated

    def test_exhausted_goes_pending(self):
        def sink(ev):
            raise RuntimeError("始终故障 key=" + SECRET_KEY_MARK)

        dropped = []
        fwd = WebhookForwarder(sink=sink, max_retries=2, on_drop=dropped.append)
        result = fwd.forward({"event_id": "w2", "event_type": "x", "payload": {}})
        self.assertEqual(result, "pending")
        self.assertEqual(fwd.attempts["w2"], 3)  # 1 + 2 次重试
        self.assertEqual(len(dropped), 1)

    def test_duplicate_idempotent(self):
        calls = []
        fwd = WebhookForwarder(sink=lambda ev: calls.append(1))
        ev = {"event_id": "w3", "event_type": "x", "payload": {}}
        self.assertEqual(fwd.forward(ev), "delivered")
        self.assertEqual(fwd.forward(ev), "duplicate")
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
