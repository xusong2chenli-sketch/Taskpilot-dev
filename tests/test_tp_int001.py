# -*- coding: utf-8 -*-
"""TP-INT-001 集成专项测试（任务书 §3 集成回归与专项验证）。

覆盖：R3 服务与 UI-003 WorkbenchService 同载、双平台配置隔离、
Key 不出 UI/事件导出、工作台北京时间三系统时区一致（子进程 TZ 法，
Windows 无 time.tzset，沿用 R3 已验证方案）、hnwb 状态映射权威表与
终态防复活、空库四卡全零、筛选/详情/账簿、needs_review 无快捷重发、
模拟发送标注与发送引擎/授权未接入口径。
全部使用临时 SQLite 与合成数据；不触网、不含真实凭据。
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from taskpilot.adapters.real_api_adapter import REAL_STATUS_MAP, map_real_status
from taskpilot.config import APP_VERSION
from taskpilot.database import Database
from taskpilot.models import Task
from taskpilot.repository import TaskRepository, platform_of_external_id
from taskpilot.services.api_config_service import (
    ApiConfigService, PLATFORM_HNWB, PLATFORM_SXJOB, PLATFORM_DEFAULT_BASE_URLS)
from taskpilot.services.node_service import NodeService
from taskpilot.services.task_service import TaskService
from taskpilot.services.workbench_service import WorkbenchService
from taskpilot.time_utils import business_now, business_now_str, to_business_naive

REPO_ROOT = Path(__file__).resolve().parents[1]
TODAY = business_now().strftime("%Y-%m-%d")
FAKE_KEY = "INT001-SYNTHETIC-KEY-DO-NOT-LEAK"  # 合成假密钥（非真实凭据）


class IntBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self._tmp.name) / "int.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.svc = WorkbenchService(self.repo, node_service=self.node)
        self.task_svc = TaskService(self.repo, node_service=self.node)

    def tearDown(self):
        self._tmp.cleanup()

    def make_task(self, **kw) -> int:
        defaults = dict(wxid="", group_name="演示群", message="第一行\n第二行",
                        scheduled_at=f"{TODAY}T09:00:00", title="集成演示任务")
        defaults.update(kw)
        return self.repo.create(Task(**defaults))

    def add_execution(self, task_id, attempt, status, detail="合成详情", simulated=1):
        with self.db.transaction() as c:
            cur = c.execute("""INSERT INTO send_executions(task_id, attempt, node_wxid,
                idempotency_key, status, simulated, detail)
                VALUES(?,?,?,?,?,?,?)""",
                (task_id, attempt, "wxid_int", f"idem-int-{task_id}-{attempt}",
                 status, simulated, detail))
            return int(cur.lastrowid)


class IntegrationLoadTests(IntBase):
    """§3-1：R3 模块与 UI-003 服务同载、版本统一。"""

    def test_version_is_int1(self):
        self.assertEqual(APP_VERSION, "0.2.1")

    def test_r3_modules_and_workbench_coexist(self):
        from taskpilot import security_utils, time_utils  # R3 新增
        from taskpilot.services.sync_service import SyncService  # R3 修订
        self.assertTrue(callable(security_utils.sanitize_payload))
        self.assertTrue(callable(time_utils.business_now))
        self.assertIsNotNone(SyncService)
        # UI-003 服务与 R3 ApiConfigService（双平台）同载可用
        self.assertIsInstance(self.svc.api_configs[PLATFORM_HNWB], ApiConfigService)
        self.assertIsInstance(self.svc.api_configs[PLATFORM_SXJOB], ApiConfigService)
        states = self.svc.get_platform_states()
        self.assertEqual(set(states), {PLATFORM_HNWB, PLATFORM_SXJOB})

    def test_repository_both_sides_methods_coexist(self):
        # R3 侧沿用方法 ＋ UI-003 新增只读方法全部存在（合并后无丢失）
        for name in ("workbench_stats", "workbench_tasks", "task_execution_summary",
                     "task_content_ledger", "runtime_events", "apply_external_status",
                     "get_external_meta", "add_send_log", "add_sync_status_log"):
            self.assertTrue(callable(getattr(self.repo, name)), name)


class PlatformIsolationTests(IntBase):
    """§3-2：双平台配置互不影响、Key 不外泄。"""

    def _save_fake_key(self, platform):
        # 走真实 save_config 路径（地址校验＋DPAPI fail closed＋连接状态计算），
        # 不用内部 _save（后者不重算 connection_state，无法验证隔离后的状态口径）。
        self.svc.api_configs[platform].save_config("https://example.invalid/openapi", FAKE_KEY)

    def test_config_isolation(self):
        self._save_fake_key(PLATFORM_HNWB)
        other = self.svc.api_configs[PLATFORM_SXJOB].get_config()
        # sxjob 预置自身默认地址（PLATFORM_DEFAULT_BASE_URLS）：隔离＝保持默认、
        # 不继承 hnwb 的地址/密钥，连接状态仍为未配置。
        self.assertEqual(other.get("api_key") or "", "")
        self.assertEqual(other.get("base_url"), PLATFORM_DEFAULT_BASE_URLS[PLATFORM_SXJOB])
        states = self.svc.get_platform_states()
        self.assertNotEqual(states[PLATFORM_HNWB]["state"], "unconfigured")
        self.assertEqual(states[PLATFORM_SXJOB]["state"], "unconfigured")

    def test_key_not_in_ui_states(self):
        for p in (PLATFORM_HNWB, PLATFORM_SXJOB):
            self._save_fake_key(p)
        blob = repr(self.svc.get_platform_states()) + repr(self.svc.get_system_states())
        self.assertNotIn(FAKE_KEY, blob)

    def test_key_not_in_event_export(self):
        self._save_fake_key(PLATFORM_HNWB)
        tid = self.make_task(external_task_id="int-key-1")
        self.repo.add_send_log(tid, False, f"发送失败：鉴权拒绝 api_key={FAKE_KEY}", simulated=True)
        # 事件文本经安全出口：导出内容不得含合成密钥原文
        path = Path(self._tmp.name) / "events.txt"
        n = self.svc.export_events(path, limit=100)
        self.assertGreater(n, 0)
        content = path.read_text(encoding="utf-8")
        self.assertNotIn(FAKE_KEY, content)


class BusinessTimezoneTests(IntBase):
    """§3-3：工作台"今日"固定北京时间，不随系统时区漂移。"""

    def test_get_stats_uses_business_today(self):
        # 北京今日任务计入、北京昨日任务不计入今日卡
        self.make_task(external_task_id="tz-today")
        self.make_task(external_task_id="tz-yesterday",
                       scheduled_at="2020-01-01T09:00:00")
        stats = self.svc.get_stats()
        self.assertEqual(stats["today_total"], 1)
        self.assertEqual(stats["today_waiting"], 1)

    def test_business_now_fixed_offset(self):
        now = business_now()
        self.assertEqual(now.utcoffset().total_seconds(), 8 * 3600)
        self.assertEqual(len(business_now_str()), 19)

    def test_three_system_timezones_subprocess(self):
        """子进程 TZ=UTC/Asia/Shanghai/America/Los_Angeles：
        转换结果与工作台今日日期完全一致（R3 已验证的 Windows 可行方案）。"""
        script = (
            "import json;"
            "from taskpilot.time_utils import to_business_naive, business_now;"
            "from taskpilot.database import Database;"
            "from taskpilot.repository import TaskRepository;"
            "from taskpilot.services.workbench_service import WorkbenchService;"
            "import tempfile, pathlib;"
            "tmp=tempfile.TemporaryDirectory();"
            "db=Database(pathlib.Path(tmp.name)/'tz.db');"
            "svc=WorkbenchService(TaskRepository(db));"
            "print(json.dumps({"
            "'conv':[to_business_naive(v) for v in "
            "['2026-12-23T01:00:00Z','2026-12-22T20:00:00-05:00',"
            "'2026-12-23T09:00:00+08:00','2026-12-23 09:00:00']],"
            "'today':business_now().strftime('%Y-%m-%d'),"
            "'stats_keys':sorted(svc.get_stats().keys())},ensure_ascii=False));"
            "tmp.cleanup()")
        outputs = []
        for tz_name in ("UTC", "Asia/Shanghai", "America/Los_Angeles"):
            env = dict(os.environ, TZ=tz_name, PYTHONPATH=str(REPO_ROOT),
                       QT_QPA_PLATFORM="offscreen")
            proc = subprocess.run([sys.executable, "-X", "utf8", "-c", script],
                                  capture_output=True, text=True, env=env,
                                  cwd=str(REPO_ROOT), timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            outputs.append(proc.stdout.strip())
        self.assertEqual(len(set(outputs)), 1, f"三种系统时区输出不一致：{outputs}")
        data = json.loads(outputs[0])
        self.assertEqual(data["conv"], ["2026-12-23T09:00:00"] * 4)
        self.assertEqual(data["today"], business_now().strftime("%Y-%m-%d"))

    def test_migration_seed_timestamp_business_tz(self):
        # migrations._now_str 与 node_service 同口径（Asia/Shanghai naive 19 位）
        from taskpilot.migrations import _now_str
        s = _now_str()
        self.assertEqual(len(s), 19)
        self.assertEqual(s[10], "T")
        self.assertEqual(s[:10], business_now().strftime("%Y-%m-%d"))


class StatusMappingIntegrationTests(IntBase):
    """§3-4：hnwb 权威状态映射（文档矛盾修正后以代码为准）＋终态防复活。"""

    def test_authoritative_map(self):
        self.assertEqual(REAL_STATUS_MAP, {
            1: "paused", 2: "pending", 3: "sending", 4: "completed",
            5: "cancelled", 6: "stopped", 7: "sending"})
        # 1 创建中→paused（状态待核验，非永久冻结）——集成修正的矛盾点
        mapped, reason = map_real_status(1)
        self.assertEqual(mapped, "paused")
        self.assertIn("状态待核验", reason)
        self.assertIn("非永久冻结", reason)

    def test_unknown_null_fail_closed(self):
        for v in (None, "", "  ", 99, "99"):
            mapped, reason = map_real_status(v)
            self.assertEqual(mapped, "paused")
            self.assertTrue(reason)

    def test_terminal_no_resurrection_via_external_status(self):
        # 权威口径＝《状态映射核对说明_TP-API-001-R3》§3：completed/cancelled/
        # sending/needs_review 不被外部状态覆盖（回退跳变不复活）；stopped 在
        # allowed_from 内属既有设计——平台超时后确认完成是推进（stopped→completed），
        # 用户手动继续（resume_task）亦从 stopped 恢复，非"复活为可执行"的漏洞。
        for terminal in ("completed", "cancelled"):
            tid = self.make_task(external_task_id=f"term-{terminal}", status=terminal)
            ok = self.repo.apply_external_status(tid, "pending", "2",
                                                 reason="集成测试：终态不得复活", source="sync")
            self.assertFalse(ok, terminal)
            self.assertEqual(self.repo.get(tid)["status"], terminal)
        tid = self.make_task(external_task_id="term-stopped", status="stopped")
        self.assertTrue(self.repo.apply_external_status(
            tid, "completed", "4", reason="平台超时后确认完成（推进）", source="sync"))
        self.assertEqual(self.repo.get(tid)["status"], "completed")
        for protected in ("sending", "needs_review"):
            tid = self.make_task(external_task_id=f"prot-{protected}", status=protected)
            self.assertFalse(self.repo.apply_external_status(
                tid, "pending", "2", reason="试图覆盖在途/待核验", source="sync"))
            self.assertEqual(self.repo.get(tid)["status"], protected)

    def test_inflight_external_sending_not_schedulable(self):
        # 3/7 平台在途：映射为 sending，UI 控制栏不给暂停/继续/停止入口
        for num in (3, 7):
            mapped, reason = map_real_status(num)
            self.assertEqual(mapped, "sending")
            self.assertTrue(reason)
        tid = self.make_task(external_task_id="inflight-1", status="sending")
        with self.assertRaises(ValueError):
            self.task_svc.pause_task(tid)
        with self.assertRaises(ValueError):
            self.task_svc.resume_task(tid)
        with self.assertRaises(ValueError):
            self.task_svc.stop_task(tid)

    def test_review_no_control_entry(self):
        tid = self.make_task(external_task_id="review-1", status="needs_review")
        for fn in (self.task_svc.pause_task, self.task_svc.resume_task,
                   self.task_svc.stop_task):
            with self.assertRaises(ValueError):
                fn(tid)
        result = self.task_svc.stop_all_tasks()
        self.assertNotIn(tid, result["stopped"])
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")

    def test_ui_control_allowed_sets(self):
        pend = self.make_task(external_task_id="ctl-p", status="pending")
        paus = self.make_task(external_task_id="ctl-a", status="paused")
        self.assertTrue(self.task_svc.pause_task(pend))
        self.assertEqual(self.repo.get(pend)["status"], "paused")
        self.assertTrue(self.task_svc.resume_task(paus))
        self.assertEqual(self.repo.get(paus)["status"], "pending")
        self.assertTrue(self.task_svc.stop_task(paus))
        self.assertEqual(self.repo.get(paus)["status"], "stopped")


class WorkbenchDataTests(IntBase):
    """§3-5：空库四卡全零、筛选/详情/账簿、模拟标注。"""

    def test_empty_stats_all_zero(self):
        stats = self.svc.get_stats()
        self.assertTrue(all(v == 0 for v in stats.values()), stats)
        self.assertEqual(self.svc.list_tasks(), [])
        self.assertEqual(self.svc.get_events(), [])

    def test_platform_filter_and_detail(self):
        h = self.make_task(external_task_id="INT-H-1", title="hnwb 演示")
        s = self.make_task(external_task_id="sxjob:INT-S-1", title="sxjob 演示",
                           source="api")
        m = self.make_task(title="手工演示")
        self.assertEqual(platform_of_external_id("INT-H-1"), "hnwb")
        self.assertEqual(platform_of_external_id("sxjob:INT-S-1"), "sxjob")
        self.assertEqual(platform_of_external_id(None), "manual")
        self.assertEqual({r["id"] for r in self.svc.list_tasks(platform="hnwb")}, {h})
        self.assertEqual({r["id"] for r in self.svc.list_tasks(platform="sxjob")}, {s})
        self.assertEqual({r["id"] for r in self.svc.list_tasks(platform="manual")}, {m})
        self.assertEqual({r["id"] for r in self.svc.list_tasks(keyword="sxjob 演示")}, {s})
        self.add_execution(h, 1, "simulated", "模拟发送成功（合成）")
        self.add_execution(h, 2, "failed", "合成失败详情")
        detail = self.svc.get_task_detail(h)
        self.assertEqual(detail["summary"]["total_attempts"], 2)
        self.assertEqual(detail["summary"]["success"], 1)
        self.assertEqual(detail["summary"]["failed"], 1)
        ledger = detail["ledger"]
        self.assertEqual(len(ledger), 2)
        self.assertTrue(all(e["simulated"] for e in ledger))
        self.assertEqual(detail["progress"]["done"], 2)

    def test_system_states_truthful(self):
        states = self.svc.get_system_states()
        self.assertFalse(states["sender"]["ok"])
        self.assertIn("模拟", states["sender"]["note"])
        # TP-SXJOB-REALSEND：真实发送功能上线（默认关闭），发送引擎已由
        # "未接入"变为"未开启"——断言随经批准的功能口径最小更新，非放宽。
        self.assertIn("未开启", states["sender"]["note"])
        self.assertFalse(states["license"]["ok"])
        self.assertIn("未接入", states["license"]["note"])
        self.assertFalse(states["node"]["ok"])  # 未配置节点如实展示
        self.assertTrue(states["database"]["ok"])


class UiIntegrationTests(unittest.TestCase):
    """§3-6：offscreen 真实控件——工作台文案北京口径/needs_review 提示/模拟标注。"""

    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtWidgets import QApplication
            cls.app = QApplication.instance() or QApplication([])
            cls.available = True
        except ImportError:
            cls.available = False

    def setUp(self):
        if not self.available:
            self.skipTest("PySide6 未安装：UI 集成测试未验证")
        from PySide6.QtWidgets import QMessageBox
        from unittest.mock import patch
        from taskpilot.ui.main_window import MainWindow
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self._tmp.name) / "ui.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure("wxid_int_ui")
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            self.win = MainWindow(self.repo)
        self.win.schedule_timer.stop()
        self.win.sync_timer.stop()
        self.page = self.win.pages["dashboard"]

    def tearDown(self):
        if not self.available:
            return
        self.win.schedule_timer.stop()
        self.win.sync_timer.stop()
        self.win.scheduler_runner.stop(wait_ms=5000)
        self.win.sync_runner.stop(wait_ms=5000)
        self.win.platform_runner.stop(wait_ms=5000)
        self.win.deleteLater()
        self._tmp.cleanup()

    def test_dashboard_beijing_label_and_clock(self):
        self.page.refresh()
        self.assertIn("北京时间", self.page.extra_stats.text())
        self.assertIn(business_now().strftime("%Y-%m-%d"), self.page.extra_stats.text())
        self.assertIn("北京时间", self.win.topbar.time_label.text())
        self.assertIn("模拟", self.win.topbar.mode_chip.text())

    def test_review_hint_no_resend(self):
        tid = self.repo.create(Task(wxid="wxid_int_ui", group_name="演示群",
                                    message="内容", scheduled_at=f"{TODAY}T09:00:00",
                                    status="needs_review", title="待核验演示"))
        self.page.refresh()
        self.page._select_row_by_id(tid)
        self.page._show_detail(self.win.workbench.get_task_detail(tid))
        self.assertFalse(self.page.review_hint.isHidden())
        self.assertFalse(self.page.pause_btn.isEnabled())
        self.assertFalse(self.page.resume_btn.isEnabled())
        self.assertFalse(self.page.stop_btn.isEnabled())

    def test_ledger_simulated_mark(self):
        tid = self.repo.create(Task(wxid="wxid_int_ui", group_name="演示群",
                                    message="内容", scheduled_at=f"{TODAY}T09:00:00",
                                    title="模拟演示"))
        with self.db.transaction() as c:
            c.execute("""INSERT INTO send_executions(task_id, attempt, node_wxid,
                idempotency_key, status, simulated, detail)
                VALUES(?,?,?,?,?,?,?)""",
                (tid, 1, "wxid_int_ui", f"idem-ui-{tid}", "simulated", 1, "模拟发送成功（合成）"))
        self.page.refresh()
        self.page._select_row_by_id(tid)
        self.page._show_detail(self.win.workbench.get_task_detail(tid))
        note_item = self.page.ledger_table.item(0, 4)
        self.assertIsNotNone(note_item)
        self.assertIn("模拟", note_item.text())


if __name__ == "__main__":
    unittest.main(verbosity=2)