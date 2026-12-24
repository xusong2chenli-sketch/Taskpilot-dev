# -*- coding: utf-8 -*-
"""TP-UI-003 专项测试：工作台只读 Service/Repository 查询（任务书 §5/§7/§12）。

覆盖：统计口径与空库、平台归类与筛选、任务详情/执行统计/内容账簿、
双平台独立状态（互不影响、不泄露 Key）、系统状态真实口径、
运行事件聚合/级别筛选/导出、控制操作状态边界。
全部使用临时 SQLite 与合成数据，不触网、不含真实凭据。
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from taskpilot.database import Database
from taskpilot.models import Task
from taskpilot.repository import TaskRepository, platform_of_external_id
from taskpilot.services.api_config_service import (
    ApiConfigService, PLATFORM_HNWB, PLATFORM_SXJOB,
    STATE_CONNECTED_VERIFIED, STATE_REAL_CONFIGURED, STATE_UNCONFIGURED)
from taskpilot.services.workbench_service import WorkbenchService
from taskpilot.time_utils import business_now

# TP-INT-001 夹具适配（非放宽断言）：夹具"今日"须与统计实现同口径（Asia/Shanghai），
# 否则系统时区非北京时（如 UTC 凌晨）夹具日期与业务日期错日导致假失败。
TODAY = business_now().strftime("%Y-%m-%d")


def make_task(ext=None, status="pending", scheduled=None, title="演示任务",
              group="演示群", message="第一行内容\n第二行内容"):
    return Task(external_task_id=ext, wxid="", group_name=group, message=message,
                scheduled_at=scheduled or f"{TODAY}T09:00:00", status=status,
                source="api" if ext else "manual", title=title)


class WorkbenchBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self._tmp.name) / "wb.db")
        self.repo = TaskRepository(self.db)
        self.svc = WorkbenchService(self.repo)

    def tearDown(self):
        self._tmp.cleanup()

    def add(self, **kw):
        tid = self.repo.create(make_task(**kw))
        self.assertIsNotNone(tid)
        return tid

    def add_execution(self, task_id, attempt, status, detail="演示详情", simulated=1):
        with self.db.transaction() as c:
            cur = c.execute("""INSERT INTO send_executions(task_id, attempt, node_wxid,
                idempotency_key, status, simulated, detail)
                VALUES(?,?,?,?,?,?,?)""",
                (task_id, attempt, "wxid_demo", f"idem-{task_id}-{attempt}",
                 status, simulated, detail))
            return int(cur.lastrowid)


class PlatformClassifyTests(unittest.TestCase):
    def test_prefix_rules(self):
        self.assertEqual(platform_of_external_id("sxjob:123"), "sxjob")
        self.assertEqual(platform_of_external_id("hnwb:9"), "hnwb")
        self.assertEqual(platform_of_external_id("123"), "hnwb")  # 旧记录兼容口径
        self.assertEqual(platform_of_external_id(""), "manual")
        self.assertEqual(platform_of_external_id(None), "manual")
        self.assertEqual(platform_of_external_id("other:7"), "other")  # 未知前缀不猜值


class StatsTests(WorkbenchBase):
    def test_empty_all_zero(self):
        s = self.svc.get_stats()
        for k in ("today_total", "today_success", "today_failed", "today_waiting",
                  "running_total", "review_total", "all_total"):
            self.assertEqual(s[k], 0, k)

    def test_today_scope_and_status_buckets(self):
        self.add(ext="1", status="simulated")
        self.add(ext="2", status="completed")
        self.add(ext="3", status="failed")
        self.add(ext="4", status="pending")
        self.add(ext="5", status="retry_wait")
        self.add(ext="6", status="sending")
        self.add(ext="7", status="needs_review")
        self.add(ext="8", status="simulated", scheduled="2000-01-01T09:00:00")  # 非今日
        s = self.svc.get_stats()
        self.assertEqual(s["today_total"], 7)
        self.assertEqual(s["today_success"], 2)
        self.assertEqual(s["today_failed"], 1)
        self.assertEqual(s["today_waiting"], 2)
        self.assertEqual(s["running_total"], 1)
        self.assertEqual(s["review_total"], 1)
        self.assertEqual(s["all_total"], 8)


class TaskListTests(WorkbenchBase):
    def setUp(self):
        super().setUp()
        self.t_hnwb = self.add(ext="101", title="hnwb任务A")
        self.t_sx = self.add(ext="sxjob:202", title="sxjob职位B")
        self.t_manual = self.add(ext=None, title="手工任务C")

    def test_platform_filter(self):
        rows = self.svc.list_tasks(platform="hnwb")
        self.assertEqual([r["id"] for r in rows], [self.t_hnwb])
        rows = self.svc.list_tasks(platform="sxjob")
        self.assertEqual([r["id"] for r in rows], [self.t_sx])
        rows = self.svc.list_tasks(platform="manual")
        self.assertEqual([r["id"] for r in rows], [self.t_manual])
        self.assertEqual(len(self.svc.list_tasks()), 3)

    def test_platform_field_attached(self):
        by_id = {r["id"]: r["platform"] for r in self.svc.list_tasks()}
        self.assertEqual(by_id[self.t_hnwb], "hnwb")
        self.assertEqual(by_id[self.t_sx], "sxjob")
        self.assertEqual(by_id[self.t_manual], "manual")

    def test_keyword_and_status_filter(self):
        rows = self.svc.list_tasks(keyword="职位B")
        self.assertEqual([r["id"] for r in rows], [self.t_sx])
        rows = self.svc.list_tasks(keyword="sxjob:202")
        self.assertEqual([r["id"] for r in rows], [self.t_sx])
        self.repo.set_status(self.t_hnwb, "failed")
        rows = self.svc.list_tasks(status="failed")
        self.assertEqual([r["id"] for r in rows], [self.t_hnwb])

    def test_keyword_like_escape(self):
        self.add(ext="303", title="100%_达成")
        rows = self.svc.list_tasks(keyword="%_")
        self.assertEqual(len(rows), 1)  # 字面匹配，不放大为通配

    def test_unknown_prefix_not_misclassified(self):
        self.add(ext="other:9", title="未知平台")
        rows = self.svc.list_tasks(platform="hnwb")
        self.assertNotIn("other:9", [r["external_task_id"] for r in rows])
        rows = self.svc.list_tasks(platform="other")
        self.assertEqual(len(rows), 1)


class DetailLedgerTests(WorkbenchBase):
    def test_missing_task(self):
        self.assertIsNone(self.svc.get_task_detail(9999))
        self.assertIsNone(self.repo.task_execution_summary(9999))
        self.assertEqual(self.repo.task_content_ledger(9999), [])

    def test_no_executions_zero_progress(self):
        tid = self.add(ext="1")
        d = self.svc.get_task_detail(tid)
        self.assertEqual(d["progress"]["total"], 0)
        self.assertEqual(d["progress"]["percent"], 0.0)
        self.assertEqual(d["ledger"], [])
        self.assertEqual(d["summary"]["total_attempts"], 0)

    def test_execution_summary_and_ledger(self):
        tid = self.add(ext="1")
        self.add_execution(tid, 1, "failed", detail="网络异常")
        self.add_execution(tid, 2, "simulated", detail="模拟发送成功")
        self.add_execution(tid, 3, "needs_review", detail="结果无法确认")
        self.add_execution(tid, 4, "sending", detail="在途")
        d = self.svc.get_task_detail(tid)
        s = d["summary"]
        self.assertEqual(s["total_attempts"], 4)
        self.assertEqual(s["success"], 1)
        self.assertEqual(s["failed"], 1)
        self.assertEqual(s["needs_review"], 1)
        self.assertEqual(s["inflight"], 1)
        self.assertEqual(d["progress"]["done"], 3)
        self.assertEqual(d["progress"]["percent"], 75.0)
        ledger = d["ledger"]
        self.assertEqual([r["seq"] for r in ledger], [1, 2, 3, 4])
        self.assertEqual(ledger[0]["summary"], "第一行内容")
        self.assertIn("第二行内容", ledger[0]["full_message"])
        self.assertEqual(ledger[2]["status"], "needs_review")
        self.assertTrue(ledger[1]["simulated"])

    def test_empty_message_summary_placeholder(self):
        tid = self.repo.create(Task(external_task_id="e1", wxid="", group_name="g",
                                    message="   ", scheduled_at=f"{TODAY}T09:00:00",
                                    title="空内容任务"))
        self.add_execution(tid, 1, "simulated")
        ledger = self.repo.task_content_ledger(tid)
        self.assertEqual(ledger[0]["summary"], "空内容任务")

    def test_long_message_summary_truncated(self):
        tid = self.add(ext="1", message="长" * 500)
        self.add_execution(tid, 1, "simulated")
        ledger = self.repo.task_content_ledger(tid)
        self.assertLessEqual(len(ledger[0]["summary"]), 80)
        self.assertEqual(len(ledger[0]["full_message"]), 500)


class PlatformStateTests(WorkbenchBase):
    def test_default_unconfigured_independent(self):
        st = self.svc.get_platform_states()
        self.assertEqual(set(st), {PLATFORM_HNWB, PLATFORM_SXJOB})
        self.assertEqual(st[PLATFORM_HNWB]["state"], STATE_UNCONFIGURED)
        self.assertEqual(st[PLATFORM_SXJOB]["state"], STATE_UNCONFIGURED)
        self.assertIn("未配置", st[PLATFORM_HNWB]["state_label"])

    def test_one_platform_error_not_affect_other(self):
        # sxjob 配置为真实已配置；hnwb 保持未配置——互不影响
        sx = ApiConfigService(self.repo, platform=PLATFORM_SXJOB)
        cfg = sx.get_config()
        cfg["connection_state"] = STATE_REAL_CONFIGURED
        cfg["api_mode"] = "real"
        sx._save(cfg)
        st = self.svc.get_platform_states()
        self.assertEqual(st[PLATFORM_SXJOB]["state"], STATE_REAL_CONFIGURED)
        self.assertIn("待验证", st[PLATFORM_SXJOB]["state_label"])
        self.assertEqual(st[PLATFORM_HNWB]["state"], STATE_UNCONFIGURED)

    def test_sync_error_label(self):
        hn = ApiConfigService(self.repo, platform=PLATFORM_HNWB)
        hn.record_sync_result({"fetched": 0}, error="HTTP 429 限流")
        st = self.svc.get_platform_states()
        self.assertEqual(st[PLATFORM_HNWB]["state_label"], "同步异常")
        self.assertIn("429", st[PLATFORM_HNWB]["last_sync_error"])
        self.assertEqual(st[PLATFORM_SXJOB]["state_label"], "未配置")

    def test_no_api_key_leak(self):
        hn = ApiConfigService(self.repo, platform=PLATFORM_HNWB)
        cfg = hn.get_config()
        cfg["api_key"] = "SECRET-KEY-DO-NOT-LEAK"
        cfg["base_url"] = "https://example.invalid/openapi"
        hn._save(cfg)
        st = self.svc.get_platform_states()
        blob = repr(st)
        self.assertNotIn("SECRET-KEY-DO-NOT-LEAK", blob)

    def test_verified_state_label(self):
        hn = ApiConfigService(self.repo, platform=PLATFORM_HNWB)
        cfg = hn.get_config()
        cfg["connection_state"] = STATE_CONNECTED_VERIFIED
        hn._save(cfg)
        st = self.svc.get_platform_states()
        self.assertIn("连接正常", st[PLATFORM_HNWB]["state_label"])


class SystemStateTests(WorkbenchBase):
    def test_truthful_defaults(self):
        # TP-LIC-001：授权格改为读取真实校验状态，本用例固定占位模式（无密钥）验证
        import unittest.mock as _mock
        with _mock.patch.dict(os.environ, {}, clear=True):
            os.environ.pop("TASKPILOT_LICENSE_SECRET", None)
            os.environ.pop("TASKPILOT_LICENSE_SECRET_FILE", None)
            st = self.svc.get_system_states()
        self.assertFalse(st["node"]["ok"])          # 未配置节点
        self.assertTrue(st["database"]["ok"])
        self.assertFalse(st["sender"]["ok"])        # 真实发送未接入
        self.assertIn("模拟", st["sender"]["note"])
        self.assertFalse(st["license"]["ok"])       # 占位模式不得谎报已授权
        self.assertIn("占位", st["license"]["note"])
        self.assertFalse(st["sync"]["ok"])          # 两平台均未验证

    def test_node_configured_reflected(self):
        self.svc.node.configure("wxid_demo_node")
        st = self.svc.get_system_states()
        self.assertTrue(st["node"]["ok"])
        self.assertEqual(st["node"]["wxid"], "wxid_demo_node")


class EventTests(WorkbenchBase):
    def setUp(self):
        super().setUp()
        self.tid = self.add(ext="1")
        self.repo.add_send_log(self.tid, True, "模拟发送成功", simulated=True)
        self.repo.add_send_log(self.tid, False, "发送失败：网络异常", simulated=True)
        self.repo.add_sync_status_log(self.tid, "2", "pending", "pending",
                                      reason="外部状态等待中")
        self.repo.add_sync_status_log(self.tid, "x", "pending", "paused",
                                      reason="详情获取失败：超时")
        with self.db.transaction() as c:
            c.execute("""INSERT INTO review_logs(task_id, action, reason, result)
                VALUES(?,?,?,?)""", (self.tid, "confirm_sent", "人工确认", "sent"))

    def test_aggregate_all_sources(self):
        events = self.svc.get_events()
        sources = {e["source"] for e in events}
        self.assertEqual(sources, {"send", "status", "review"})
        self.assertEqual(len(events), 5)
        # 时间倒序且为 ISO 格式
        times = [e["time"] for e in events]
        self.assertEqual(times, sorted(times, reverse=True))
        for t in times:
            self.assertIn("T", t)

    def test_level_filter(self):
        errors = self.svc.get_events(level="error")
        self.assertTrue(all(e["level"] == "error" for e in errors))
        self.assertEqual(len(errors), 1)
        self.assertIn("发送失败", errors[0]["text"])
        warnings = self.svc.get_events(level="warning")
        self.assertEqual(len(warnings), 2)  # 状态失败升级 + 核验

    def test_source_filter(self):
        self.assertEqual(len(self.svc.get_events(source="send")), 2)
        self.assertEqual(len(self.svc.get_events(source="review")), 1)

    def test_simulated_text_not_real_success(self):
        events = self.svc.get_events(source="send")
        ok_text = next(e["text"] for e in events if e["level"] == "info")
        self.assertIn("模拟发送成功", ok_text)
        self.assertNotIn("真实", ok_text)

    def test_export(self):
        out = Path(self._tmp.name) / "events.txt"
        n = self.svc.export_events(out)
        self.assertEqual(n, 5)
        text = out.read_text(encoding="utf-8")
        self.assertIn("[ERROR]", text)
        self.assertIn("人工核验", text)

    def test_empty_events(self):
        db2 = Database(Path(self._tmp.name) / "empty.db")
        svc2 = WorkbenchService(TaskRepository(db2))
        self.assertEqual(svc2.get_events(), [])
        out = Path(self._tmp.name) / "empty.txt"
        self.assertEqual(svc2.export_events(out), 0)


class ControlBoundaryTests(WorkbenchBase):
    """控制操作状态边界（任务书 §7：不能仅测按钮点击）。"""

    def test_pause_only_from_pending(self):
        tid = self.add(ext="1", status="pending")
        ok = self.repo.apply_external_status(tid, "paused", "paused", reason="人工暂停")
        self.assertTrue(ok)
        self.assertEqual(self.repo.get(tid)["status"], "paused")

    def test_sending_cannot_be_paused_or_stopped(self):
        tid = self.add(ext="1", status="sending")
        for target in ("paused", "stopped"):
            ok = self.repo.apply_external_status(tid, target, target, reason="控制操作")
            self.assertFalse(ok)
            self.assertEqual(self.repo.get(tid)["status"], "sending")

    def test_needs_review_not_interrupted(self):
        tid = self.add(ext="1", status="needs_review")
        ok = self.repo.apply_external_status(tid, "pending", "pending", reason="试图重新入队")
        self.assertFalse(ok)  # 不提供绕过核验的快捷重试路径
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")

    def test_terminal_states_not_resurrected(self):
        for terminal in ("completed", "cancelled", "simulated", "failed"):
            tid = self.add(ext=f"t-{terminal}", status=terminal)
            ok = self.repo.apply_external_status(tid, "pending", "pending", reason="试图复活")
            self.assertFalse(ok)
            self.assertEqual(self.repo.get(tid)["status"], terminal)

    def test_resume_paused_to_pending(self):
        tid = self.add(ext="1", status="paused")
        ok = self.repo.apply_external_status(tid, "pending", "pending", reason="人工继续")
        self.assertTrue(ok)
        self.assertEqual(self.repo.get(tid)["status"], "pending")

    def test_auto_sync_toggle_persisted(self):
        # 默认 auto_sync_enabled=True（migrations 默认值）；关闭 hnwb 不影响 sxjob
        hn = ApiConfigService(self.repo, platform=PLATFORM_HNWB)
        sx = ApiConfigService(self.repo, platform=PLATFORM_SXJOB)
        hn.set_auto_sync_enabled(False)
        self.assertFalse(hn.get_config()["auto_sync_enabled"])
        self.assertTrue(sx.get_config()["auto_sync_enabled"])  # 平台独立
        hn.set_auto_sync_enabled(True)
        self.assertTrue(hn.get_config()["auto_sync_enabled"])  # 持久化往返


if __name__ == "__main__":
    unittest.main()