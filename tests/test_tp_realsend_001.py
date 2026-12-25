# -*- coding: utf-8 -*-
"""TP-SXJOB-REALSEND：真实发送（模拟人工键鼠发送企业微信群）专项测试。

覆盖：
- AutoWeComSender（全部注入假驱动，不触碰真机键鼠/剪贴板/企业微信窗口）：
  空内容拒绝、窗口未找到中止、前台二次校验失败中止、正常流程（键序/剪贴板
  内容/审计 CSV/simulated=False）、提交前异常（确定未发送可重试）、
  最终 Enter 异常（结果不确定 → 抛出交由调度层转人工核验，绝不重发）；
- RoutingSender：开关关闭走模拟、开启未映射拒绝（不猜测）、开启已映射转真实、
  无解析器直接使用原始群名；
- SettingsService 真实发送开关键值读写（默认关闭，持久化 "1"/"0"）；
- 调度终态：真实发送成功落 completed（send_logs.simulated=0）、
  发送器异常转 needs_review。

说明：本文件不发送任何真实消息、不打开任何窗口；假驱动仅记录调用序列。
"""
import csv
import unittest
from pathlib import Path

from taskpilot.models import SendResult
from taskpilot.services.scheduler import TaskScheduler
from taskpilot.services.sender import MockWeComSender, RoutingSender
from taskpilot.services.settings_service import SettingsService
from taskpilot.services.wxwork_auto import AutoWeComSender, VK_A, VK_F, VK_V

from test_reliability import BaseCase, NOW


class FakeDriver:
    """假键鼠/窗口驱动：只记录调用序列，不产生任何真实输入。

    fail_at：'combo'＝搜索阶段组合键异常（提交前）；'clip2'＝正文粘贴异常
    （提交前）；'final_enter'＝第二次 Enter（正文提交）异常（提交后不确定）。
    """

    def __init__(self, hwnd=12345, foreground_ok=True, fail_at=None):
        self.hwnd = hwnd
        self.foreground_ok = foreground_ok
        self.fail_at = fail_at
        self.calls: list[tuple] = []
        self.search_wait_s = 0.0
        self._enter_count = 0
        self._clip_count = 0

    def find_wecom(self):
        self.calls.append(("find",))
        return self.hwnd

    def activate(self, hwnd):
        self.calls.append(("activate", hwnd))
        return True

    def is_foreground_wecom(self):
        self.calls.append(("fg",))
        return self.foreground_ok

    def press(self, vk):
        self.calls.append(("press", vk))

    def combo(self, vk):
        if self.fail_at == "combo":
            raise OSError("组合键注入失败（模拟）")
        self.calls.append(("combo", vk))

    def enter(self):
        self._enter_count += 1
        if self.fail_at == "final_enter" and self._enter_count >= 2:
            raise OSError("Enter 注入失败（模拟，消息可能已发出）")
        self.calls.append(("enter",))

    def esc(self):
        self.calls.append(("esc",))

    def ensure_foreground(self, hwnd):
        self.calls.append(("ensure_fg", hwnd))

    def clipboard_set_text(self, text):
        self._clip_count += 1
        if self.fail_at == "clip2" and self._clip_count >= 2:
            raise OSError("剪贴板被占用（模拟）")
        self.calls.append(("clip", text))

    def wait(self, seconds):
        self.calls.append(("wait", seconds))

    def seq(self):
        return [c[0] for c in self.calls if c[0] != "wait"]


class AutoSenderTests(BaseCase):
    def _sender(self, drv):
        return AutoWeComSender(driver=drv, audit_path=Path(self.tmp.name) / "audit.csv")

    def test_empty_content_rejected_without_touching_driver(self):
        drv = FakeDriver()
        r = self._sender(drv).send("wx1", "  ", "正文")
        self.assertFalse(r.success)
        self.assertFalse(r.simulated)
        self.assertFalse(r.retryable)
        self.assertIn("为空", r.detail)
        self.assertEqual(drv.calls, [])  # 校验在任何键鼠动作之前

    def test_window_not_found_aborts_retryable(self):
        drv = FakeDriver(hwnd=0)
        r = self._sender(drv).send("wx1", "测试群A", "正文")
        self.assertFalse(r.success)
        self.assertFalse(r.simulated)
        self.assertTrue(r.retryable)
        self.assertIn("未找到企业微信窗口", r.detail)
        self.assertEqual(drv.seq(), ["find"])  # 未找到窗口即止

    def test_foreground_check_failure_aborts_before_send(self):
        drv = FakeDriver(foreground_ok=False)
        r = self._sender(drv).send("wx1", "测试群A", "正文")
        self.assertFalse(r.success)
        self.assertTrue(r.retryable)
        self.assertIn("二次校验失败", r.detail)
        # 中止发生在正文粘贴之前 → 确定未发送
        self.assertEqual(drv.seq(), ["find", "activate", "combo", "combo",
                                     "clip", "combo", "enter", "ensure_fg", "fg"])
        self.assertEqual([c for c in drv.calls if c[0] == "clip"],
                         [("clip", "测试群A")])

    def test_normal_flow_key_sequence_clipboard_and_audit(self):
        drv = FakeDriver()
        sender = self._sender(drv)
        r = sender.send("wx1", "测试群A", "泗县招聘网职位播报")
        self.assertTrue(r.success)
        self.assertFalse(r.simulated)
        self.assertIn("[真实发送]", r.detail)
        self.assertIn("测试群A", r.detail)
        self.assertEqual(drv.seq(), ["find", "activate", "combo", "combo", "clip",
                                     "combo", "enter", "ensure_fg", "fg",
                                     "clip", "combo", "enter"])
        self.assertEqual([c[1] for c in drv.calls if c[0] == "combo"],
                         [VK_F, VK_A, VK_V, VK_V])
        self.assertEqual([c[1] for c in drv.calls if c[0] == "clip"],
                         ["测试群A", "泗县招聘网职位播报"])
        self.assertEqual(sum(1 for c in drv.calls if c[0] == "enter"), 2)
        with sender.audit_path.open(encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[0], ["time", "group", "msg_len", "result", "note"])
        self.assertEqual(rows[1][1], "测试群A")
        self.assertEqual(rows[1][3], "OK")
        # 审计不落消息正文，只记长度
        self.assertEqual(rows[1][2], str(len("泗县招聘网职位播报")))
        self.assertNotIn("泗县招聘网职位播报", "".join(rows[1]))

    def test_pre_submit_exception_is_retryable_not_sent(self):
        drv = FakeDriver(fail_at="combo")
        r = self._sender(drv).send("wx1", "测试群A", "正文")
        self.assertFalse(r.success)
        self.assertTrue(r.retryable)
        self.assertIn("发送前异常（未发送）", r.detail)

    def test_clipboard_failure_before_submit_retryable(self):
        drv = FakeDriver(fail_at="clip2")
        r = self._sender(drv).send("wx1", "测试群A", "正文")
        self.assertFalse(r.success)
        self.assertTrue(r.retryable)
        self.assertIn("发送前异常", r.detail)

    def test_final_enter_exception_raises_for_needs_review(self):
        drv = FakeDriver(fail_at="final_enter")
        with self.assertRaises(RuntimeError) as ctx:
            self._sender(drv).send("wx1", "测试群A", "正文")
        self.assertIn("不确定", str(ctx.exception))


class _StubSettings:
    def __init__(self, real):
        self._real = real

    def get_real_send(self):
        return self._real


class _RealStub:
    def __init__(self):
        self.calls = []

    def send(self, wxid, group, message):
        self.calls.append((wxid, group, message))
        return SendResult(True, "[真实发送] stub", simulated=False)


class _RaiseReal:
    def __init__(self, exc):
        self.exc = exc
        self.calls = []

    def send(self, wxid, group, message):
        self.calls.append((wxid, group, message))
        raise self.exc


class RoutingSenderTests(BaseCase):
    def test_off_routes_to_mock(self):
        mock, real = MockWeComSender(), _RealStub()
        rs = RoutingSender(mock, real, _StubSettings(False), lambda g: (g, "mapped"))
        r = rs.send("wx1", "群", "正文")
        self.assertTrue(r.simulated)
        self.assertEqual(len(mock.calls), 1)
        self.assertEqual(real.calls, [])

    def test_on_unmapped_rejected(self):
        mock, real = MockWeComSender(), _RealStub()
        rs = RoutingSender(mock, real, _StubSettings(True), lambda g: ("", "unmapped"))
        r = rs.send("wx1", "外部群名", "正文")
        self.assertFalse(r.success)
        self.assertFalse(r.simulated)
        self.assertFalse(r.retryable)
        self.assertIn("[真实发送拒绝]", r.detail)
        self.assertIn("外部群名", r.detail)
        self.assertEqual(real.calls, [])
        self.assertEqual(mock.calls, [])  # 不回落模拟

    def test_on_mapped_uses_actual_group(self):
        real = _RealStub()
        rs = RoutingSender(MockWeComSender(), real, _StubSettings(True),
                           lambda g: ("测试群A", "mapped"))
        r = rs.send("wx1", "外部群名", "正文")
        self.assertTrue(r.success)
        self.assertFalse(r.simulated)
        self.assertEqual(real.calls, [("wx1", "测试群A", "正文")])

    def test_on_without_resolver_uses_raw_group(self):
        real = _RealStub()
        rs = RoutingSender(MockWeComSender(), real, _StubSettings(True))
        rs.send("wx1", "测试群B", "正文")
        self.assertEqual(real.calls, [("wx1", "测试群B", "正文")])

    def test_real_exception_propagates(self):
        boom = RuntimeError("真实发送结果不确定（可能已发出）")
        rs = RoutingSender(MockWeComSender(), _RaiseReal(boom), _StubSettings(True))
        with self.assertRaises(RuntimeError):
            rs.send("wx1", "测试群A", "正文")


class SettingsToggleTests(BaseCase):
    def test_default_off_and_persistence(self):
        self.assertFalse(self.settings.get_real_send())
        self.assertTrue(self.settings.set_real_send(True))
        self.assertTrue(self.settings.get_real_send())
        self.assertEqual(self.repo.get_setting(SettingsService.REAL_SEND_KEY), "1")
        # 新实例重读同一库仍为开启（持久化生效）
        self.assertTrue(SettingsService(self.repo).get_real_send())
        self.settings.set_real_send(False)
        self.assertEqual(self.repo.get_setting(SettingsService.REAL_SEND_KEY), "0")
        self.assertFalse(SettingsService(self.repo).get_real_send())


class _ResultSender:
    def __init__(self, result=None, exc=None):
        self.result = result
        self.exc = exc
        self.calls = []

    def send(self, wxid, group, message):
        self.calls.append((wxid, group, message))
        if self.exc:
            raise self.exc
        return self.result


class SchedulerTerminalTests(BaseCase):
    def test_real_success_finalizes_completed(self):
        sender = _ResultSender(SendResult(True, "[真实发送] 目标群=测试群A 已提交",
                                          simulated=False))
        sched = TaskScheduler(self.repo, sender=sender)
        tid = self.make_task(group_name="测试群A", message="职位播报")
        sched.run_due(now=NOW)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "completed")
        logs = self.repo.list_send_logs(tid)
        self.assertTrue(logs)
        self.assertFalse(bool(logs[0]["simulated"]))
        self.assertIn("[真实发送]", logs[0]["detail"])

    def test_mock_success_stays_simulated(self):
        sender = _ResultSender(SendResult(True, "[模拟发送] 成功。未实际发送。", True))
        sched = TaskScheduler(self.repo, sender=sender)
        tid = self.make_task()
        sched.run_due(now=NOW)
        self.assertEqual(self.repo.get(tid)["status"], "simulated")

    def test_real_exception_needs_review_not_resent(self):
        sender = _ResultSender(exc=RuntimeError("真实发送结果不确定（可能已发出）"))
        sched = TaskScheduler(self.repo, sender=sender)
        tid = self.make_task(group_name="测试群A", message="职位播报")
        sched.run_due(now=NOW)
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "needs_review")
        self.assertEqual(len(sender.calls), 1)  # 绝不自动重发
        # 再跑一轮，needs_review 不被领取
        sched.run_due(now=NOW)
        self.assertEqual(len(sender.calls), 1)


if __name__ == "__main__":
    unittest.main()
