"""TP-UI-002 新增：业务页面与 SQLite 数据服务集成专项测试（QT_QPA_PLATFORM=offscreen）。

覆盖任务书 §5 十二项验收：
①工作台统计与 SQLite 一致 ②任务列表/搜索/筛选/详情 ③Mock 同步后页面见新任务
④API 配置保存重启保留 ⑤群配置 CRUD/启停/操作记录 ⑥发送记录查询/模拟标注/详情
⑦人工核验走真实 ReviewService 不绕过安全 ⑧节点 wxid 规则零回退 ⑨异常不崩溃
⑩后台同步时 GUI 仍可操作 ⑪旧库升级历史保留 ⑫全量回归（独立命令，见测试报告）。

真实性说明：
- offscreen 离屏渲染驱动真实 PySide6 控件与真实 SQLite/服务层，不等同真实桌面交互；
- 所有发送/同步均为模拟功能，不连接任何外部平台、不真实发送企业微信消息；
- QMessageBox/QInputDialog 以桩替换防阻塞；未安装 PySide6 时整文件跳过（不虚报通过）；
- 人工核验存活守卫、节点单 wxid 精确匹配等安全逻辑均由服务层保证，UI 不绕过。
"""
import os
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import (QApplication, QMessageBox, QLineEdit, QInputDialog, QLabel)
    from PySide6.QtCore import QCoreApplication, QTimer
    PYSIDE_AVAILABLE = True
except ImportError:
    PYSIDE_AVAILABLE = False

if PYSIDE_AVAILABLE:
    from taskpilot.config import DATA_DIR
    from taskpilot.database import Database
    from taskpilot.models import Task
    from taskpilot.repository import TaskRepository
    from taskpilot.migrations import (SCHEMA_VERSION, get_user_version,
                                      API_CONFIG_KEY, API_TASK_GROUP_CONFIG_KEY)
    from taskpilot.services.node_service import NodeService
    from taskpilot.services.sync_service import (MockTaskAdapter, TaskSourceAdapter,
                                                 SyncError, SyncErrorKind)
    from taskpilot.services.send_authorization import SendAuthorizationService
    from taskpilot.services.review_service import ReviewService
    from taskpilot.services.api_config_service import ApiConfigService, mask_api_key
    from taskpilot.services.task_group_service import TaskGroupService
    from taskpilot.ui.main_window import MainWindow
    from taskpilot.ui.pages.task_page import TaskDetailDialog
    from taskpilot.ui.components.status_badge import status_label

PAST = "2020-01-01T00:00:00"
FUTURE = "2099-01-01T09:00:00"
SECRET_KEY = "[REDACTED:openai_key]"
NODE_WXID = "wxid_ui"
NOW_FMT = "%Y-%m-%dT%H:%M:%S"


def pump(seconds: float = 0.05):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.005)


def wait_until(predicate, timeout: float = 4.0):
    """在 GUI 事件循环中等待条件成立（处理队列信号），超时返回 False。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        QCoreApplication.processEvents()
        time.sleep(0.01)
    return predicate()


if PYSIDE_AVAILABLE:
    class SlowMockAdapter(TaskSourceAdapter):
        """慢速模拟数据源：fetch_tasks 休眠模拟耗时同步，验证 GUI 不阻塞。"""
        name = "slow_mock"
        simulated = True

        def __init__(self, records, delay: float = 0.3):
            self._records = records
            self._delay = delay

        def fetch_tasks(self):
            time.sleep(self._delay)
            return list(self._records)


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：UI 集成测试跳过（未验证）")
class UiBase(unittest.TestCase):
    NODE_WXID = NODE_WXID

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "ui.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(self.NODE_WXID)
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            self.win = MainWindow(self.repo)
            pump(0.02)
        self.win.schedule_timer.stop()
        self.win.sync_timer.stop()
        self.win.sync.adapter = MockTaskAdapter(records=[
            {"external_task_id": "UI-MOCK-001", "wxid": self.NODE_WXID, "group_name": "UI模拟群",
             "message": "UI 集成测试模拟消息", "scheduled_at": FUTURE}])

    def tearDown(self):
        self.win.schedule_timer.stop(); self.win.sync_timer.stop()
        self.win.scheduler_runner.stop(wait_ms=5000)
        self.win.sync_runner.stop(wait_ms=5000)
        self.win.deleteLater()
        pump(0.05)
        self.tmp.cleanup()

    def make_task(self, **kw) -> int:
        defaults = dict(wxid=self.NODE_WXID, group_name="群", message="内容", scheduled_at=PAST)
        defaults.update(kw)
        return self.repo.create(Task(**defaults))


# ---------------------------------------------------------------- ① 工作台统计

class DashboardStatsConsistency(UiBase):
    def test_empty_state_shows_zero_and_empty_hint(self):
        # 【书面豁免 TP-UI-003】工作台改四张今日口径卡＋扩展统计行（任务书 §3.3/§11）：
        # card_all 由 extra_stats 文本承接，全库统计改用 repo.workbench_stats。
        page = self.win.pages["dashboard"]
        page.refresh()
        stats = self.repo.workbench_stats(datetime.now().strftime("%Y-%m-%d"))
        self.assertEqual(stats["all_total"], 0)
        self.assertIn("全库任务 0", page.extra_stats.text())
        self.assertEqual(page.card_today.value_label.text(), "0")
        self.assertEqual(page.table.rowCount(), 0)
        self.assertFalse(page.empty.isHidden())

    def test_all_cards_match_sqlite_stats(self):
        today = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        self.make_task(scheduled_at=today)                              # pending 今日
        t2 = self.make_task(scheduled_at=FUTURE); self.repo.set_status(t2, "simulated")
        t3 = self.make_task(scheduled_at=PAST); self.repo.set_status(t3, "failed")
        t4 = self.make_task(scheduled_at=PAST); self.repo.set_status(t4, "needs_review")
        page = self.win.pages["dashboard"]
        page.refresh()
        # 【书面豁免 TP-UI-003】四卡为今日口径（today_success/today_failed/today_waiting），
        # 全库/执行中/待核验在 extra_stats 如实展示；断言仍逐卡对照 SQLite 真实统计。
        stats = self.repo.workbench_stats(datetime.now().strftime("%Y-%m-%d"))
        self.assertIn(f"全库任务 {stats['all_total']}", page.extra_stats.text())
        self.assertIn(f"待人工核验 {stats['review_total']}", page.extra_stats.text())
        self.assertEqual(page.card_today.value_label.text(), str(stats["today_total"]))
        self.assertEqual(page.card_success.value_label.text(), str(stats["today_success"]))
        self.assertEqual(page.card_waiting.value_label.text(), str(stats["today_waiting"]))
        self.assertEqual(page.card_failed.value_label.text(), str(stats["today_failed"]))
        self.assertEqual(stats["all_total"], 4)

    def test_cards_refresh_after_status_change(self):
        # 【书面豁免 TP-UI-003】四卡为今日口径：夹具计划时间改用今日，
        # 状态变化→卡片随之变化的断言意图不变。
        tid = self.make_task(scheduled_at=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
        page = self.win.pages["dashboard"]
        page.refresh()
        self.assertEqual(page.card_waiting.value_label.text(), "1")
        self.repo.set_status(tid, "simulated")
        page.refresh()
        self.assertEqual(page.card_waiting.value_label.text(), "0")
        self.assertEqual(page.card_success.value_label.text(), "1")


# ---------------------------------------------------------------- ② 任务管理

class TaskListSearchFilterDetail(UiBase):
    def test_search_by_external_id_and_title(self):
        tid = self.make_task(external_task_id="API20261222001", title="每日业务通知")
        self.win.external_search.setText("API20261222001")
        self.win.refresh()
        self.assertEqual(self.win.table.rowCount(), 1)
        self.assertEqual(self.win.table.item(0, 0).text(), str(tid))
        self.win.external_search.setText("每日业务通知")
        self.win.refresh()
        self.assertEqual(self.win.table.rowCount(), 1)
        self.win.external_search.setText("不存在的编号XYZ")
        self.win.refresh()
        self.assertEqual(self.win.table.rowCount(), 0)
        self.assertFalse(self.win.pages["tasks"].empty.isHidden())

    def test_status_filter(self):
        self.make_task()                                   # pending
        t_bad = self.make_task(); self.repo.set_status(t_bad, "failed")
        self.win.status_filter.setCurrentIndex(self.win.status_filter.findData("failed"))
        self.win.refresh()
        self.assertEqual(self.win.table.rowCount(), 1)
        self.assertEqual(self.win.table.item(0, 0).text(), str(t_bad))

    def test_detail_dialog_includes_created_at(self):
        tid = self.make_task(external_task_id="API-DETAIL-1", title="详情任务")
        row = self.repo.get(tid)
        self.assertTrue(row.get("created_at"))
        dlg = TaskDetailDialog(self.win, row)
        labels = [lab.text() for lab in dlg.findChildren(QLabel)]
        self.assertIn("创建时间", labels)
        self.assertIn("外部任务编号", labels)
        self.assertIn("同步时间", labels)
        dlg.deleteLater()

    def test_paused_stopped_needs_review_display(self):
        t1 = self.make_task(); self.repo.set_status(t1, "paused")
        t2 = self.make_task(); self.repo.set_status(t2, "stopped")
        t3 = self.make_task(); self.repo.set_status(t3, "needs_review")
        self.win.refresh()
        texts = {self.win.table.item(i, 0).text(): self.win.table.item(i, 5).text()
                 for i in range(self.win.table.rowCount())}
        self.assertEqual(texts[str(t1)], status_label("paused"))
        self.assertEqual(texts[str(t2)], status_label("stopped"))
        self.assertEqual(texts[str(t3)], "待人工核验")


# ---------------------------------------------------------------- ③⑩ Mock 同步 + GUI 响应

class MockSyncGuiResponsive(UiBase):
    def test_manual_sync_gui_alive_and_task_visible(self):
        record = {"external_task_id": "UI-SLOW-001", "wxid": self.NODE_WXID,
                  "group_name": "慢同步群", "message": "慢速模拟消息", "scheduled_at": FUTURE}
        self.win.sync.adapter = SlowMockAdapter([record], delay=0.3)
        self.win.switch_page("sync")
        page = self.win.pages["sync"]
        counter = {"n": 0}
        timer = QTimer(); timer.setInterval(10)
        timer.timeout.connect(lambda: counter.__setitem__("n", counter["n"] + 1))
        timer.start()
        # 完成回调会弹"模拟同步结果"信息框：离屏环境以桩替换防模态阻塞（不放宽任何断言）
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            self.win.manual_sync()
            pump(0.15)
            # 同步仍在后台进行：GUI 事件循环存活（定时器多次触发），按钮禁用防重复
            self.assertGreater(counter["n"], 5)
            self.assertTrue(self.win._manual_sync_pending)
            self.assertFalse(page.sync_btn.isEnabled())
            # 后台同步期间界面仍可操作：切换页面不崩溃
            self.win.switch_page("tasks"); pump(0.02)
            self.win.switch_page("sync"); pump(0.02)
            done = wait_until(lambda: not self.win._manual_sync_pending, timeout=4.0)
        timer.stop()
        self.assertTrue(done)
        self.assertTrue(page.sync_btn.isEnabled())
        self.assertIsNotNone(self.repo.find_external("UI-SLOW-001"))
        page.refresh_status()
        self.assertIn("获取 1", page.status_label.text())
        self.assertIn("新增 1", page.status_label.text())
        self.assertIn("模拟", page.status_label.text())

    def test_sync_network_error_no_crash(self):
        self.win.sync.adapter = MockTaskAdapter(
            error=SyncError(SyncErrorKind.NETWORK, "模拟网络异常（测试用，非真实请求）"))
        self.win.switch_page("sync")
        page = self.win.pages["sync"]
        with patch.object(QMessageBox, "warning"), patch.object(QMessageBox, "information"):
            self.win.manual_sync()
            self.assertTrue(wait_until(lambda: not self.win._manual_sync_pending, timeout=4.0))
        self.assertTrue(page.sync_btn.isEnabled())
        page.refresh_status()
        self.assertIn("失败 1", page.status_label.text())
        # 同步失败不破坏已有任务
        self.assertEqual(len(self.repo.list_all()), 0)

    def test_duplicate_sync_skipped_restores_button(self):
        self.win.switch_page("sync")
        page = self.win.pages["sync"]
        self.win.sync._sync_lock.acquire()          # 模拟已有同步占用服务层互斥
        try:
            with patch.object(QMessageBox, "information"):
                self.win.manual_sync()
                self.assertTrue(wait_until(lambda: not self.win._manual_sync_pending, timeout=4.0))
            self.assertTrue(page.sync_btn.isEnabled())   # busy 分支也恢复按钮
        finally:
            self.win.sync._sync_lock.release()


# ---------------------------------------------------------------- ④ API 配置持久化

class ApiConfigPersist(UiBase):
    def test_save_persist_reopen_and_mask(self):
        self.win.api_config.save_config("https://example.invalid/api", SECRET_KEY)
        db2 = Database(self.db.path)
        cfg = ApiConfigService(TaskRepository(db2)).get_config()
        self.assertEqual(cfg["base_url"], "https://example.invalid/api")
        self.assertEqual(cfg["api_key"], SECRET_KEY)
        page = self.win.pages["sync"]
        page.refresh()
        self.assertEqual(page.api_key.echoMode(), QLineEdit.Password)
        self.assertIn("****", page.key_mask_label.text())
        self.assertNotIn(SECRET_KEY, page.key_mask_label.text())
        self.assertNotIn(SECRET_KEY, mask_api_key(SECRET_KEY))

    def test_clear_config(self):
        self.win.api_config.save_config("https://example.invalid/api", SECRET_KEY)
        self.win.api_config.clear_config()
        cfg = self.win.api_config.get_config()
        self.assertEqual(cfg["base_url"], "")
        self.assertEqual(cfg["api_key"], "")

    def test_key_not_in_log_file(self):
        self.win.api_config.save_config("https://example.invalid/api", SECRET_KEY)
        self.win.api_config.test_connection()
        log_path = DATA_DIR / "logs" / "taskpilot.log"
        if log_path.exists():
            self.assertNotIn(SECRET_KEY, log_path.read_text(encoding="utf-8", errors="replace"))


# ---------------------------------------------------------------- ⑤ 群配置 CRUD

class GroupCrud(UiBase):
    def test_add_update_delete_mapping_and_operation_log(self):
        page = self.win.pages["groups"]
        page.mapping_external.setText("外部群A")
        page.mapping_actual.setText("实际群A")
        page.add_mapping()
        cfg = self.win.task_group.get_config()
        self.assertEqual(cfg["mappings"]["外部群A"], "实际群A")
        self.assertTrue(any(e["operation"] == "新增映射" for e in self.win.task_group.operation_log()))
        # 修改：选中行回填后改实际群名
        page.table.selectRow(0)
        page._on_mapping_selected()
        page.mapping_actual.setText("实际群A改")
        page.update_mapping()
        self.assertEqual(self.win.task_group.get_config()["mappings"]["外部群A"], "实际群A改")
        self.assertTrue(any(e["operation"] == "修改映射" for e in self.win.task_group.operation_log()))
        # 删除：二次确认 No 不删
        page.table.selectRow(0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            page.delete_mapping()
        self.assertIn("外部群A", self.win.task_group.get_config()["mappings"])
        # 二次确认 Yes 删除
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            page.delete_mapping()
        self.assertNotIn("外部群A", self.win.task_group.get_config()["mappings"])
        self.assertTrue(any(e["operation"] == "删除映射" for e in self.win.task_group.operation_log()))

    def test_duplicate_add_rejected(self):
        page = self.win.pages["groups"]
        page.mapping_external.setText("外部群B")
        page.mapping_actual.setText("实际群B")
        page.add_mapping()
        page.mapping_external.setText("外部群B")
        page.mapping_actual.setText("实际群B2")
        with patch.object(QMessageBox, "warning") as warn:
            page.add_mapping()
            self.assertTrue(warn.called)
        self.assertEqual(len(self.win.task_group.get_config()["mappings"]), 1)

    def test_enable_disable_and_resolve_safety(self):
        page = self.win.pages["groups"]
        page.group_name.setText("外部群C")
        page.enabled.setChecked(True)
        with patch.object(QMessageBox, "information"):
            page.save()
        mapped, st = self.win.task_group.resolve_group("外部群C")
        self.assertEqual(st, "unmapped")          # 无映射不自动等同
        self.assertIsNone(mapped)
        self.win.task_group.add_mapping("外部群C", "实际群C")
        mapped, st = self.win.task_group.resolve_group("外部群C")
        self.assertEqual(st, "mapped")
        self.assertEqual(mapped, "实际群C")
        self.win.task_group.set_enabled(False)
        mapped, st = self.win.task_group.resolve_group("外部群C")
        self.assertEqual(st, "disabled")
        self.assertIsNone(mapped)

    def test_operation_log_persist_reopen(self):
        self.win.task_group.set_group_name("默认群X")
        self.win.task_group.add_mapping("外部群D", "实际群D")
        db2 = Database(self.db.path)
        svc2 = TaskGroupService(TaskRepository(db2))
        self.assertEqual(svc2.get_config()["default_group_name"], "默认群X")
        self.assertEqual(svc2.get_config()["mappings"]["外部群D"], "实际群D")
        self.assertGreaterEqual(len(svc2.operation_log()), 2)


# ---------------------------------------------------------------- ⑥ 发送记录

class SendLogQuery(UiBase):
    def test_search_by_task_id_external_group_and_filter(self):
        t_ok = self.make_task(external_task_id="API-LOG-1", group_name="成功群")
        t_bad = self.make_task(group_name="失败群")
        self.repo.add_send_log(t_ok, True, "模拟发送成功")
        self.repo.add_send_log(t_bad, False, "模拟失败：示例错误")
        page = self.win.pages["history"]
        page.refresh()
        self.assertEqual(page.table.rowCount(), 2)
        page.search.setText("API-LOG-1")          # 外部编号匹配
        self.assertEqual(page.table.rowCount(), 1)
        page.search.setText("失败群")
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.table.item(0, 2).text(), "失败群")
        page.search.setText("")
        page.result_filter.setCurrentIndex(page.result_filter.findData(True))
        self.assertEqual(page.table.rowCount(), 1)
        self.assertIn("成功（模拟）", page.table.item(0, 5).text())
        page.result_filter.setCurrentIndex(page.result_filter.findData(False))
        self.assertEqual(page.table.rowCount(), 1)
        self.assertIn("失败（模拟）", page.table.item(0, 5).text())
        self.assertIn("示例错误", page.table.item(0, 6).text())

    def test_simulated_label_and_task_detail_entry(self):
        tid = self.make_task(group_name="详情群")
        self.repo.add_send_log(tid, True, "模拟发送成功")
        page = self.win.pages["history"]
        page.refresh()
        page.table.selectRow(0)
        self.assertEqual(page.selected_task_id(), tid)
        with patch.object(self.win, "show_task_detail") as detail:
            page.show_task_detail()
            detail.assert_called_once_with(tid)


# ---------------------------------------------------------------- ⑦ 人工核验真实服务

class ReviewRealService(UiBase):
    def test_confirm_not_sent_no_lease_requeues(self):
        tid = self.make_task()
        self.repo.set_status(tid, "needs_review")
        page = self.win.pages["review"]
        page.refresh()
        page.table.selectRow(0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
             patch.object(QInputDialog, "getText", return_value=("已核实未发送", True)), \
             patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            page.confirm_not_sent()
        row = self.repo.get(tid)
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["retry_count"], 0)        # 核验不改业务重试计数
        self.assertTrue(any(r["action"] == "confirm_not_sent" for r in self.repo.list_review_logs(tid)))

    def test_confirm_sent_no_lease_terminal(self):
        tid = self.make_task()
        self.repo.set_status(tid, "needs_review")
        page = self.win.pages["review"]
        page.refresh()
        page.table.selectRow(0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
             patch.object(QInputDialog, "getText", return_value=("已核实已发送", True)), \
             patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            page.confirm_sent()
        self.assertEqual(self.repo.get(tid)["status"], "simulated")
        self.assertTrue(any(l["success"] for l in self.repo.list_send_logs(tid)))

    def test_live_lease_rejects_then_recovers_after_release(self):
        tid = self.make_task()
        token = self.repo.claim_task(tid, datetime.now().strftime(NOW_FMT))
        auth = SendAuthorizationService(self.db)
        ok, reason, grant = auth.authorize(tid, token, self.NODE_WXID)
        self.assertTrue(ok, reason)
        auth.mark_sending(grant["execution_id"])
        self.repo.set_status(tid, "needs_review")     # 超时恢复转核验，但租约仍活跃
        page = self.win.pages["review"]
        page.refresh()
        page.table.selectRow(0)
        # 执行者存活：核验被安全拒绝，状态不变，按钮恢复
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
             patch.object(QInputDialog, "getText", return_value=("已核实", True)), \
             patch.object(QMessageBox, "warning") as warn, \
             patch.object(QMessageBox, "information"):
            page.confirm_not_sent()
            self.assertTrue(warn.called)
            self.assertIn("安全拒绝", warn.call_args[0][1])
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")
        self.assertTrue(page.confirm_not_sent_btn.isEnabled())
        self.assertTrue(page.confirm_sent_btn.isEnabled())
        # 确认旧执行者停止（释放租约）后才放行
        auth.release_abandoned(grant["execution_id"], grant["lease_id"],
                               "测试：确认执行者停止", grant["fence_token"])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
             patch.object(QInputDialog, "getText", return_value=("执行者已停止，核实未发送", True)), \
             patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
            page.confirm_not_sent()
        self.assertEqual(self.repo.get(tid)["status"], "pending")

    def test_reason_required_by_service(self):
        tid = self.make_task()
        self.repo.set_status(tid, "needs_review")
        svc = ReviewService(self.repo)
        with self.assertRaises(ValueError):
            svc.confirm_not_sent(tid, "   ")
        with self.assertRaises(ValueError):
            svc.confirm_sent(tid, "")
        self.assertEqual(self.repo.get(tid)["status"], "needs_review")


# ---------------------------------------------------------------- ⑧ 节点规则零回退

class NodeRuleIntact(UiBase):
    def test_change_node_sweeps_mismatch_and_validates(self):
        t_match = self.make_task(wxid=self.NODE_WXID)        # 原匹配，改节点后不匹配
        t_new = self.make_task(wxid="wxid_new")              # 改节点后匹配
        self.node.change_node("wxid_new")
        self.assertEqual(self.repo.get(t_match)["status"], "failed")   # 清扫不匹配
        self.assertEqual(self.repo.get(t_new)["status"], "pending")    # 匹配保留
        self.assertFalse(self.node.validate_task_wxid(self.NODE_WXID)[0])
        self.assertTrue(self.node.validate_task_wxid("wxid_new")[0])
        page = self.win.pages["node"]
        page.refresh()
        self.assertIn("wxid_new", page.info_label.text())
        self.assertGreaterEqual(page.log_table.rowCount(), 1)

    def test_validate_rejects_empty_null_space_mismatch(self):
        self.assertFalse(self.node.validate_task_wxid("")[0])
        self.assertFalse(self.node.validate_task_wxid(None)[0])
        self.assertFalse(self.node.validate_task_wxid("   ")[0])
        self.assertFalse(self.node.validate_task_wxid("other_wxid")[0])
        self.assertTrue(self.node.validate_task_wxid(self.NODE_WXID)[0])

    def test_unconfigured_node_rejects_all(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            db = Database(Path(tmp.name) / "fresh.db")
            node = NodeService(db)                          # 未配置
            self.assertFalse(node.validate_task_wxid("any_wxid")[0])
            self.assertFalse(node.validate_task_wxid("")[0])
        finally:
            tmp.cleanup()


# ---------------------------------------------------------------- ⑨ 异常不崩溃

class ErrorHandling(UiBase):
    def test_dashboard_refresh_error_no_crash(self):
        page = self.win.pages["dashboard"]
        # 【书面豁免 TP-UI-003】工作台统计改走 repo.workbench_stats，注入同一异常验证不崩溃
        with patch.object(self.repo, "workbench_stats", side_effect=RuntimeError("db down")), \
             patch.object(QMessageBox, "warning") as warn:
            page.refresh()
            self.assertTrue(warn.called)

    def test_history_refresh_error_no_crash(self):
        page = self.win.pages["history"]
        with patch.object(self.repo, "search_send_logs", side_effect=RuntimeError("db down")), \
             patch.object(QMessageBox, "warning") as warn:
            page.refresh()
            self.assertTrue(warn.called)

    def test_review_refresh_error_no_crash(self):
        page = self.win.pages["review"]
        with patch.object(page.review, "list_pending", side_effect=RuntimeError("db down")), \
             patch.object(QMessageBox, "warning") as warn:
            page.refresh()
            self.assertTrue(warn.called)

    def test_node_refresh_error_no_crash(self):
        page = self.win.pages["node"]
        with patch.object(self.win.node_service, "get_node", side_effect=RuntimeError("db down")), \
             patch.object(QMessageBox, "warning") as warn:
            page.refresh()
            self.assertTrue(warn.called)

    def test_group_refresh_error_no_crash(self):
        page = self.win.pages["groups"]
        with patch.object(self.win.task_group, "get_config", side_effect=RuntimeError("db down")), \
             patch.object(QMessageBox, "warning") as warn:
            page.refresh()
            self.assertTrue(warn.called)

    def test_sync_refresh_error_no_crash(self):
        page = self.win.pages["sync"]
        with patch.object(self.win.api_config, "get_config", side_effect=RuntimeError("db down")), \
             patch.object(QMessageBox, "warning") as warn:
            page.refresh()
            self.assertTrue(warn.called)

    def test_main_refresh_error_no_crash(self):
        with patch.object(self.win.service, "search", side_effect=RuntimeError("db down")), \
             patch.object(QMessageBox, "warning") as warn:
            self.win.refresh()
            self.assertTrue(warn.called)


# ---------------------------------------------------------------- ⑪ 旧库升级 UI 可见

@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：旧库升级 UI 测试跳过（未验证）")
class LegacyUpgradeUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_v5_to_v6_history_visible_in_ui(self):
        tmp = tempfile.TemporaryDirectory()
        win = None
        try:
            db = Database(Path(tmp.name) / "legacy.db")
            repo = TaskRepository(db)
            NodeService(db).configure(NODE_WXID)
            tid = repo.create(Task(wxid=NODE_WXID, group_name="历史群", message="历史消息",
                                   scheduled_at=PAST, external_task_id="LEGACY-V5"))
            repo.add_send_log(tid, True, "历史发送日志")
            logs_before = repo.list_send_logs()
            # 构造真实 v5 结构（去掉 v6 新列/新表/配置键，版本回置 5）
            with db.transaction() as c:
                for col in ("title", "external_status", "external_created_at",
                            "external_updated_at", "synced_at", "sync_error"):
                    c.execute(f"ALTER TABLE tasks DROP COLUMN {col}")
                c.execute("DROP TABLE task_external_meta")
                c.execute("DROP TABLE sync_status_logs")
                c.execute("DELETE FROM app_settings WHERE key IN (?,?)",
                          (API_CONFIG_KEY, API_TASK_GROUP_CONFIG_KEY))
                c.execute("PRAGMA user_version = 5")
            db2 = Database(db.path)                 # 重开触发 v5→v6 迁移
            repo2 = TaskRepository(db2)
            with db2.transaction() as c:
                self.assertEqual(get_user_version(c), SCHEMA_VERSION)
            self.assertEqual(repo2.list_send_logs(), logs_before)   # 日志零丢失
            self.assertEqual(len(repo2.list_all()), 1)
            with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"):
                win = MainWindow(repo2)
                pump(0.02)
            win.schedule_timer.stop(); win.sync_timer.stop()
            win.switch_page("tasks")
            win.refresh()
            ext_col = [win.table.item(i, 9).text() for i in range(win.table.rowCount())]
            self.assertIn("LEGACY-V5", ext_col)
            win.switch_page("history")
            win.pages["history"].refresh()
            self.assertGreaterEqual(win.pages["history"].table.rowCount(), 1)
        finally:
            if win is not None:
                win.schedule_timer.stop(); win.sync_timer.stop()
                win.scheduler_runner.stop(wait_ms=5000)
                win.sync_runner.stop(wait_ms=5000)
                win.deleteLater()
                pump(0.05)
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()