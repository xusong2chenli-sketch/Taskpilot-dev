"""TP-API-001（0.1.8）新增：外部平台模拟 API 系统专项测试。

核心验收原则：**全部通信通过真实 HTTP 请求**完成——MockPlatformServer 在
127.0.0.1 随机端口启动独立 ThreadingHTTPServer，TaskPilot 经
HttpMockApiAdapter（urllib 真实请求）同步，绝不直接读取模拟服务内部数据库。

覆盖任务书 §12 十八项：
①模拟HTTP服务启动 ②API Key正确/错误 ③分页 ④增量同步 ⑤任务新增 ⑥任务修改
⑦任务去重 ⑧状态变化 ⑨wxid完全匹配 ⑩wxid不匹配 ⑪异常字段 ⑫网络超时
⑬500错误 ⑭多次同步一致性 ⑮SQLite持久化 ⑯UI手动同步 ⑰UI自动同步
⑱原有测试回归（独立全量命令，见测试报告）。
另覆盖 §8 全部故障注入类型（401/403/404/429/500/503/超时/坏JSON/缺字段/
分页不完整/增量重复）、内容变更 sending 保护、wxid 变更保护、游标持久化、
API 模式门控、真实适配器占位拒绝。

真实性说明：
- 模拟平台是 TaskPilot 本地模拟服务，不是真实业务平台（hnwb.net）；
- 全部任务/节点/Key 为虚构演示数据；UI 测试 offscreen 离屏渲染，不等同真实桌面交互；
- 不真实发送企业微信消息；未安装 PySide6 时 UI 部分跳过（不虚报通过）。
"""
import json
import os
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from mock_platform.server import MockPlatformServer
from taskpilot.adapters.mock_api_adapter import HttpMockApiAdapter
from taskpilot.adapters.real_api_adapter import RealApiAdapter
from taskpilot.database import Database
from taskpilot.repository import TaskRepository
from taskpilot.services.api_config_service import ApiConfigService
from taskpilot.services.node_service import NodeService
from taskpilot.services.sync_service import SyncService, SyncError, SyncErrorKind

DEMO_NODE = "wxid_demo_node"          # fixtures 演示节点（虚构）
TEST_KEY = "tp-test-demo-key-001"     # 虚构测试 Key，非真实凭据
FUTURE = "2099-01-01T09:00:00"


def http_json(method, url, key=None, body=None, timeout=5.0):
    """原始 HTTP 请求助手：返回 (status, payload)。HTTPError 也读取响应体。"""
    headers = {"Accept": "application/json"}
    if key is not None:
        headers["X-API-Key"] = key
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    last_exc = None
    for _attempt in range(3):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                payload = json.loads(raw.decode("utf-8"))
            except ValueError:
                payload = {"raw": raw.decode("utf-8", errors="replace")}
            return e.code, payload
        except (ConnectionAbortedError, ConnectionResetError) as e:
            # Windows 环回偶发连接中止（HTTP/1.1 连接关闭竞态）：有限重试，
            # 不掩盖业务错误（HTTPError 照常返回状态码与响应体）。
            last_exc = e
            time.sleep(0.1)
        except urllib.error.URLError as e:
            if isinstance(getattr(e, "reason", None), (ConnectionAbortedError, ConnectionResetError)):
                last_exc = e
                time.sleep(0.1)
                continue
            raise
    raise last_exc


class HttpPlatformBase(unittest.TestCase):
    """每个用例独立启动真实 HTTP 模拟服务（随机端口）+ 独立 TaskPilot 数据库。"""

    def setUp(self):
        self.server = MockPlatformServer(port=0, api_key=TEST_KEY, db_path=":memory:")
        self.server.start_background()
        self.base = self.server.base_url
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "tp.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(DEMO_NODE)
        self.api_config = ApiConfigService(self.repo)
        self.adapter = HttpMockApiAdapter(self.base, TEST_KEY, timeout=5)
        self.sync = SyncService(self.repo, adapter=self.adapter, node_service=self.node,
                                api_config=self.api_config)

    def tearDown(self):
        self.server.stop()
        self.tmp.cleanup()

    def url(self, path):
        return self.base + path

    def arm_fault(self, fault_type, times=1, hang_seconds=None):
        body = {"type": fault_type, "times": times}
        if hang_seconds is not None:
            body["hang_seconds"] = hang_seconds
        status, payload = http_json("POST", self.url("/api/v1/admin/fault"), TEST_KEY, body)
        self.assertEqual(status, 200)
        self.assertEqual(payload["armed"], fault_type)

    def create_task_http(self, ext_id, **overrides):
        body = {"external_task_id": ext_id, "title": "HTTP新增任务", "wxid": DEMO_NODE,
                "group_name": "模拟业务一群", "message": "通过真实 HTTP 新增的虚构任务",
                "scheduled_at": "2099-03-01T09:00:00+08:00", "status": "pending"}
        body.update(overrides)
        status, payload = http_json("POST", self.url("/api/v1/tasks"), TEST_KEY, body)
        self.assertEqual(status, 201)
        return payload["task"]


# ---------------------------------------------------------------- ① 服务启动与鉴权

class ServerStartupAuthTests(HttpPlatformBase):
    def test_server_starts_and_health(self):
        status, payload = http_json("GET", self.url("/health"))  # 免鉴权
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(payload["simulated"])
        self.assertIn("不是真实业务平台", payload["note"])

    def test_correct_key_lists_26_tasks(self):
        status, payload = http_json("GET", self.url("/api/v1/tasks?page=1&page_size=100"), TEST_KEY)
        self.assertEqual(status, 200)
        self.assertEqual(payload["total"], 26)

    def test_wrong_key_401(self):
        status, payload = http_json("GET", self.url("/api/v1/tasks"), "tp-wrong-key")
        self.assertEqual(status, 401)
        self.assertEqual(payload["error"]["code"], "unauthorized")

    def test_missing_key_401(self):
        status, _ = http_json("GET", self.url("/api/v1/tasks"))
        self.assertEqual(status, 401)

    def test_adapter_health_check_ok_and_wording(self):
        result = self.adapter.health_check()
        self.assertTrue(result["ok"])
        self.assertTrue(result["simulated"])
        self.assertIn("模拟平台可达", result["message"])
        self.assertIn("不是真实业务平台", result["message"])
        self.assertNotIn("连接成功", result["message"])

    def test_adapter_health_check_wrong_key(self):
        bad = HttpMockApiAdapter(self.base, "tp-wrong-key", timeout=5)
        result = bad.health_check()
        self.assertFalse(result["ok"])
        self.assertIn("鉴权失败", result["message"])


# ---------------------------------------------------------------- ③ 分页

class PaginationTests(HttpPlatformBase):
    def test_three_pages_and_adapter_aggregation(self):
        ids = []
        for page in (1, 2, 3):
            status, payload = http_json(
                "GET", self.url(f"/api/v1/tasks?page={page}&page_size=10"), TEST_KEY)
            self.assertEqual(status, 200)
            self.assertEqual(payload["total_pages"], 3)
            ids.extend(t["external_task_id"] for t in payload["tasks"])
        self.assertEqual(len(ids), 26)
        self.assertEqual(len(set(ids)), 26)
        # 适配器真实 HTTP 分页聚合
        records = self.adapter.fetch_tasks()
        self.assertEqual(len(records), 26)
        self.assertEqual(len({r["external_task_id"] for r in records}), 26)

    def test_page_param_validation(self):
        status, _ = http_json("GET", self.url("/api/v1/tasks?page=0"), TEST_KEY)
        self.assertEqual(status, 400)
        status, _ = http_json("GET", self.url("/api/v1/tasks?page_size=101"), TEST_KEY)
        self.assertEqual(status, 400)
        status, _ = http_json("GET", self.url("/api/v1/tasks?page=abc"), TEST_KEY)
        self.assertEqual(status, 400)


# ---------------------------------------------------------------- ④ 增量同步与游标

class IncrementalSyncTests(HttpPlatformBase):
    def test_updated_since_strict_greater(self):
        status, payload = http_json(
            "GET", self.url("/api/v1/tasks?updated_since=2026-12-22T09%3A00%3A00%2B08%3A00&page_size=100"),
            TEST_KEY)
        self.assertEqual(status, 200)
        ids = {t["external_task_id"] for t in payload["tasks"]}
        # 严格大于 09:00:00：002(09:15) 与 023~026(09:01~09:04)
        self.assertEqual(ids, {"MOCK-API-002", "MOCK-API-023", "MOCK-API-024",
                               "MOCK-API-025", "MOCK-API-026"})

    def test_bad_updated_since_400(self):
        status, _ = http_json("GET", self.url("/api/v1/tasks?updated_since=not-a-time"), TEST_KEY)
        self.assertEqual(status, 400)

    def test_cursor_persisted_and_incremental_second_sync(self):
        first = self.sync.sync_now()
        self.assertEqual(first["inserted"], 21)
        cursor = self.api_config.get_incremental_cursor()
        self.assertEqual(cursor, "2026-12-22T09:15:00+0800")  # fixtures 最大 updated_at（入库规范化为 %z 无冒号）
        second = self.sync.sync_now()
        self.assertEqual(second["fetched"], 0)   # 无新变化 → 增量空拉取
        self.assertEqual(second["inserted"], 0)
        # 游标重启保留（重开数据库读取）
        db2 = Database(self.db.path)
        cfg2 = ApiConfigService(TaskRepository(db2)).get_config()
        self.assertEqual(cfg2["incremental_cursor"], cursor)

    def test_incremental_picks_up_new_task(self):
        self.sync.sync_now()
        self.create_task_http("MOCK-NEW-001")
        result = self.sync.sync_now()
        self.assertEqual(result["fetched"], 1)
        self.assertEqual(result["inserted"], 1)
        self.assertIsNotNone(self.repo.find_external("MOCK-NEW-001"))
        new_cursor = self.api_config.get_incremental_cursor()
        self.assertGreater(new_cursor, "2026-12-22T09:15:00+08:00")

    def test_failed_sync_keeps_cursor(self):
        self.sync.sync_now()
        cursor = self.api_config.get_incremental_cursor()
        self.arm_fault("server_error")
        result = self.sync.sync_now()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(self.api_config.get_incremental_cursor(), cursor)  # 失败不推进


# ---------------------------------------------------------------- ⑤⑥ CRUD 与状态操作（HTTP）

class TaskCrudHttpTests(HttpPlatformBase):
    def test_create_and_duplicate_409(self):
        self.create_task_http("MOCK-NEW-002")
        status, payload = http_json("POST", self.url("/api/v1/tasks"), TEST_KEY,
                                    {"external_task_id": "MOCK-NEW-002"})
        self.assertEqual(status, 409)
        self.assertEqual(payload["error"]["code"], "duplicate")

    def test_create_validation(self):
        status, _ = http_json("POST", self.url("/api/v1/tasks"), TEST_KEY, {"title": "缺ID"})
        self.assertEqual(status, 400)
        status, _ = http_json("POST", self.url("/api/v1/tasks"), TEST_KEY,
                              {"external_task_id": "X-1", "status": "bogus"})
        self.assertEqual(status, 400)

    def test_detail_and_404(self):
        status, payload = http_json("GET", self.url("/api/v1/tasks/MOCK-API-001"), TEST_KEY)
        self.assertEqual(status, 200)
        self.assertEqual(payload["task"]["external_task_id"], "MOCK-API-001")
        status, _ = http_json("GET", self.url("/api/v1/tasks/NO-SUCH-ID"), TEST_KEY)
        self.assertEqual(status, 404)

    def test_put_update_advances_updated_at(self):
        before = http_json("GET", self.url("/api/v1/tasks/MOCK-API-001"), TEST_KEY)[1]["task"]
        time.sleep(1.1)  # updated_at 秒级精度，确保推进
        status, payload = http_json("PUT", self.url("/api/v1/tasks/MOCK-API-001"), TEST_KEY,
                                    {"message": "修改后的虚构消息", "title": "修改后的标题"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["task"]["message"], "修改后的虚构消息")
        self.assertGreater(payload["task"]["updated_at"], before["updated_at"])

    def test_status_actions(self):
        for action, expected in (("pause", "paused"), ("resume", "pending"),
                                 ("stop", "stopped"), ("cancel", "cancelled")):
            status, payload = http_json(
                "POST", self.url(f"/api/v1/tasks/MOCK-API-001/{action}"), TEST_KEY, {})
            self.assertEqual(status, 200)
            self.assertEqual(payload["task"]["status"], expected)

    def test_soft_delete(self):
        status, payload = http_json("DELETE", self.url("/api/v1/tasks/MOCK-API-026"), TEST_KEY)
        self.assertEqual(status, 200)
        self.assertTrue(payload["deleted"])
        status, _ = http_json("GET", self.url("/api/v1/tasks/MOCK-API-026"), TEST_KEY)
        self.assertEqual(status, 404)
        _, listing = http_json("GET", self.url("/api/v1/tasks?page_size=100"), TEST_KEY)
        self.assertEqual(listing["total"], 25)


# ---------------------------------------------------------------- ⑨⑩⑪ 节点规则与异常字段（真实 HTTP 同步）

class NodeRuleAndFieldTests(HttpPlatformBase):
    def test_full_sync_wxid_filtering(self):
        result = self.sync.sync_now()
        self.assertEqual(result["fetched"], 26)
        self.assertEqual(result["inserted"], 21)          # 001~006 + 012~026
        self.assertEqual(result["skipped_wxid_mismatch"], 1)   # 007 其他节点
        self.assertEqual(result["skipped_wxid_empty"], 2)      # 008 空串 / 009 NULL
        self.assertEqual(result["skipped_format"], 1)          # 010 缺消息
        self.assertEqual(result["failed"], 1)                  # 011 时间非法
        self.assertTrue(result["simulated"])
        self.assertIsNotNone(self.repo.find_external("MOCK-API-001"))
        self.assertIsNone(self.repo.find_external("MOCK-API-007"))
        self.assertIsNone(self.repo.find_external("MOCK-API-008"))
        self.assertIsNone(self.repo.find_external("MOCK-API-009"))
        self.assertIsNone(self.repo.find_external("MOCK-API-010"))
        self.assertIsNone(self.repo.find_external("MOCK-API-011"))
        kinds = {e["kind"] for e in result["errors"]}
        self.assertIn("wxid_mismatch", kinds)
        self.assertIn("wxid_empty", kinds)

    def test_exact_match_only_no_fuzzy(self):
        # 本机节点改为其他值：原匹配任务全部拒绝（精确匹配，不模糊）。
        # 已配置节点必须走 change_node（单节点约束：configure 仅限首次）。
        self.node.change_node("wxid_another_demo")
        result = self.sync.sync_now()
        self.assertEqual(result["inserted"], 0)
        # 21 条原匹配任务 + 007 共 22 条不匹配；010 缺消息按格式先拒（先于 wxid 校验）
        self.assertEqual(result["skipped_wxid_mismatch"], 22)
        self.assertEqual(result["skipped_wxid_empty"], 2)  # 008/009 空值仍按空拒绝

    def test_initial_external_status_mapping(self):
        self.sync.sync_now()
        expectations = {"MOCK-API-001": "pending", "MOCK-API-003": "paused",
                        "MOCK-API-004": "stopped", "MOCK-API-005": "cancelled",
                        "MOCK-API-006": "completed"}
        for ext, local in expectations.items():
            row = self.repo.find_external(ext)
            self.assertEqual(row["status"], local, ext)
            self.assertEqual(row["external_status"],
                             "pending" if ext == "MOCK-API-001" else local)

    def test_timezone_converted_to_local_naive(self):
        self.sync.sync_now()
        row = self.repo.find_external("MOCK-API-001")
        # 本机时区 Asia/Shanghai（+08:00）→ naive 本地时间；无时区后缀
        self.assertEqual(row["scheduled_at"], "2099-01-01T09:00:00")
        self.assertNotIn("+", row["scheduled_at"])


# ---------------------------------------------------------------- ⑦⑧ 去重、状态变化、内容变更

class DedupAndChangeTests(HttpPlatformBase):
    def test_dedup_via_duplicate_incremental_fault(self):
        first = self.sync.sync_now()
        self.assertEqual(first["inserted"], 21)
        # 故障注入：忽略增量游标重复返回全量 → 客户端去重必须兜住。
        # times=3：适配器分页拉取 3 页，每页请求都需命中故障才能返回全量。
        self.arm_fault("duplicate_incremental", times=3)
        second = self.sync.sync_now()
        self.assertEqual(second["fetched"], 26)
        self.assertEqual(second["inserted"], 0)
        self.assertEqual(second["skipped_duplicate"], 21)
        self.assertEqual(len(self.repo.list_all()), 21)

    def test_multiple_sync_consistency(self):
        for _ in range(3):
            self.arm_fault("duplicate_incremental", times=3)  # 覆盖 3 页分页请求
            self.sync.sync_now()
        self.assertEqual(len(self.repo.list_all()), 21)
        ids = [r["external_task_id"] for r in self.repo.list_all()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_external_status_change_sync(self):
        self.sync.sync_now()
        for action, local in (("pause", "paused"), ("stop", "stopped"), ("cancel", "cancelled")):
            http_json("POST", self.url(f"/api/v1/tasks/MOCK-API-001/{action}"), TEST_KEY, {})
            # 强制全量返回，绕开时钟先后问题；times=3 覆盖适配器 3 页分页请求
            self.arm_fault("duplicate_incremental", times=3)
            result = self.sync.sync_now()
            self.assertGreaterEqual(result["status_changes"], 1)
            self.assertEqual(self.repo.find_external("MOCK-API-001")["status"], local)
        # 终态保护：cancelled 为本地终态（不在 allowed_from 白名单），
        # 外部 resume 不得复活终态任务——保守阻断，只记日志（发送安全零回退）。
        http_json("POST", self.url("/api/v1/tasks/MOCK-API-001/resume"), TEST_KEY, {})
        self.arm_fault("duplicate_incremental", times=3)
        self.sync.sync_now()
        row = self.repo.find_external("MOCK-API-001")
        self.assertEqual(row["status"], "cancelled")          # 终态不被复活
        self.assertEqual(row["external_status"], "cancelled")  # 保护分支不改任务字段，只记日志
        logs = self.repo.list_sync_status_logs(row["id"])
        self.assertTrue(any(l["external_status"] == "pending" and l["to_status"] == "cancelled"
                            for l in logs))  # resume 请求被记录且保守阻断

    def test_content_change_updated(self):
        self.create_task_http("MOCK-CHG-001")
        self.sync.sync_now()
        time.sleep(1.1)
        http_json("PUT", self.url("/api/v1/tasks/MOCK-CHG-001"), TEST_KEY,
                  {"message": "变更后的消息内容", "scheduled_at": "2099-04-01T10:00:00+08:00"})
        result = self.sync.sync_now()
        self.assertEqual(result["updated"], 1)
        row = self.repo.find_external("MOCK-CHG-001")
        self.assertEqual(row["message"], "变更后的消息内容")
        self.assertEqual(row["scheduled_at"], "2099-04-01T10:00:00")

    def test_content_change_sending_protected(self):
        self.create_task_http("MOCK-CHG-002")
        self.sync.sync_now()
        row = self.repo.find_external("MOCK-CHG-002")
        with self.db.transaction() as c:  # 测试布置：模拟在途发送状态
            c.execute("UPDATE tasks SET status='sending' WHERE id=?", (row["id"],))
        time.sleep(1.1)
        http_json("PUT", self.url("/api/v1/tasks/MOCK-CHG-002"), TEST_KEY,
                  {"message": "不应覆盖在途发送任务"})
        self.arm_fault("duplicate_incremental", times=3)  # 覆盖 3 页分页请求
        result = self.sync.sync_now()
        self.assertEqual(result["updated"], 0)
        after = self.repo.find_external("MOCK-CHG-002")
        self.assertEqual(after["status"], "sending")          # 不打断在途发送
        self.assertNotEqual(after["message"], "不应覆盖在途发送任务")

    def test_wxid_change_not_bypass_node_rule(self):
        self.create_task_http("MOCK-CHG-003")
        self.sync.sync_now()
        time.sleep(1.1)
        http_json("PUT", self.url("/api/v1/tasks/MOCK-CHG-003"), TEST_KEY,
                  {"wxid": "wxid_other_node"})
        self.arm_fault("duplicate_incremental", times=3)  # 覆盖 3 页分页请求
        result = self.sync.sync_now()
        row = self.repo.find_external("MOCK-CHG-003")
        self.assertEqual(row["wxid"], DEMO_NODE)              # 归属不被更新
        self.assertEqual(row["status"], "paused")             # 安全策略暂停
        self.assertTrue(any(e.get("kind") == "wxid_change" for e in result["errors"]))

    def test_sqlite_persistence_reopen(self):
        self.sync.sync_now()
        db2 = Database(self.db.path)
        repo2 = TaskRepository(db2)
        self.assertIsNotNone(repo2.find_external("MOCK-API-001"))
        self.assertEqual(len(repo2.list_all()), 21)


# ---------------------------------------------------------------- ⑫⑬ §8 故障注入全类型

class FaultInjectionTests(HttpPlatformBase):
    def _expect_sync_error_kind(self, fault, kind):
        self.arm_fault(fault)
        result = self.sync.sync_now()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["errors"][0]["kind"], kind)
        return result

    def test_401_auth(self):
        self._expect_sync_error_kind("unauthorized", "auth")

    def test_403_auth(self):
        self._expect_sync_error_kind("forbidden", "auth")

    def test_404_server(self):
        self._expect_sync_error_kind("not_found", "server")

    def test_429_server(self):
        self._expect_sync_error_kind("rate_limited", "server")

    def test_500_server(self):
        result = self._expect_sync_error_kind("server_error", "server")
        self.assertIn("500", result["errors"][0]["reason"])

    def test_503_server(self):
        self._expect_sync_error_kind("unavailable", "server")

    def test_network_timeout(self):
        self.arm_fault("timeout", hang_seconds=3)
        adapter = HttpMockApiAdapter(self.base, TEST_KEY, timeout=0.5)
        start = time.monotonic()
        with self.assertRaises(SyncError) as ctx:
            adapter.fetch_tasks()
        elapsed = time.monotonic() - start
        self.assertEqual(ctx.exception.kind, SyncErrorKind.NETWORK)
        self.assertLess(elapsed, 2.5)  # 客户端超时先于服务端挂起结束

    def test_bad_json_format(self):
        self._expect_sync_error_kind("bad_json", "format")

    def test_missing_field_batch_not_lost(self):
        self.arm_fault("missing_field")  # 首条（按 updated_at 排序为 006）剔除 wxid
        result = self.sync.sync_now()
        self.assertEqual(result["fetched"], 26)
        self.assertGreaterEqual(result["inserted"], 20)   # 单条异常不丢批
        self.assertEqual(result["skipped_wxid_empty"], 3)  # 008/009 + 被剔除首条

    def test_incomplete_page_no_crash(self):
        self.arm_fault("incomplete_page")
        result = self.sync.sync_now()
        self.assertLess(result["fetched"], 26)   # 首页被截断
        self.assertGreater(result["inserted"], 0)
        self.assertEqual(result["failed"], 0)

    def test_fault_recovery_next_sync_ok(self):
        self.arm_fault("server_error")
        first = self.sync.sync_now()
        self.assertEqual(first["failed"], 1)
        self.assertEqual(first["errors"][0]["kind"], "server")  # 整批服务端故障
        result = self.sync.sync_now()  # 故障次数限定，自动复位 → 拉取成功
        self.assertEqual(result["fetched"], 26)
        self.assertEqual(result["inserted"], 21)
        # fixtures 固有坏数据 011（时间非法）单条格式错误仍在，但不阻塞批次与游标
        self.assertEqual(result["failed"], 1)
        bad_time = [e for e in result["errors"] if "计划时间" in str(e.get("reason", ""))]
        self.assertEqual([e["external_task_id"] for e in bad_time], ["MOCK-API-011"])
        self.assertIsNotNone(self.api_config.get_incremental_cursor())  # 游标正常推进

    def test_sync_failure_preserves_existing_tasks(self):
        self.sync.sync_now()
        self.arm_fault("server_error", times=2)
        self.sync.sync_now()
        self.assertEqual(len(self.repo.list_all()), 21)  # 失败不清空本地任务

    def test_unreachable_server_network_error(self):
        self.server.stop()
        result = self.sync.sync_now()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["errors"][0]["kind"], "network")
        # tearDown 再次 stop 需安全：重置标记
        self.server._thread = None


# ---------------------------------------------------------------- 配置模式 / 连接测试 / 真实适配器占位

class ApiModeAndConnectionTests(HttpPlatformBase):
    def test_default_mode_mock_and_real_rejected(self):
        # 【书面豁免 TP-API-001-R1】0.1.8 原断言：real 模式一律拒绝（占位未适配）。
        # R1 已实现真实只读适配：未配置地址/Key 时仍拒绝（安全门控保留），
        # 配置齐备后允许切 real（connection_state=real_configured，未验证连接）。
        # 豁免依据：TP-API-001-R1 任务书 §二/§六；详见交付文档已知问题与豁免清单。
        self.assertEqual(self.api_config.get_config()["api_mode"], "mock")
        with self.assertRaises(ValueError):
            self.api_config.set_api_mode("real")  # 未配置：仍拒绝
        with self.assertRaises(ValueError):
            self.api_config.set_api_mode("bogus")
        self.assertEqual(self.api_config.get_config()["api_mode"], "mock")
        self.api_config.save_config(self.base, TEST_KEY)
        config = self.api_config.set_api_mode("real")  # 配置齐备：R1 允许
        self.assertEqual(config["api_mode"], "real")
        self.assertEqual(config["connection_state"], "real_configured")
        self.assertIsNone(config["incremental_cursor"])  # 换模式清游标
        self.api_config.set_api_mode("mock")
        self.assertEqual(self.api_config.get_config()["api_mode"], "mock")

    def test_test_mock_connection_ok(self):
        self.api_config.save_config(self.base, TEST_KEY)
        result = self.api_config.test_mock_connection()
        self.assertTrue(result["ok"])
        self.assertIn("模拟平台可达", result["message"])
        self.assertNotIn("连接成功", result["message"])
        self.assertNotIn(TEST_KEY, result["message"])

    def test_test_mock_connection_wrong_key(self):
        self.api_config.save_config(self.base, "tp-wrong-key")
        result = self.api_config.test_mock_connection()
        self.assertFalse(result["ok"])
        self.assertIn("鉴权失败", result["message"])

    def test_test_mock_connection_unconfigured(self):
        result = self.api_config.test_mock_connection()
        self.assertFalse(result["ok"])
        self.assertIn("未配置", result["message"])

    def test_key_never_in_logs_during_mock_connection(self):
        self.api_config.save_config(self.base, TEST_KEY)
        with self.assertLogs("taskpilot", level="INFO") as captured:
            self.api_config.test_mock_connection()
        text = "\n".join(captured.output)
        self.assertNotIn(TEST_KEY, text)
        self.assertIn("****", text)

    def test_clear_config_clears_cursor(self):
        self.sync.sync_now()
        self.assertIsNotNone(self.api_config.get_incremental_cursor())
        self.api_config.clear_config()
        self.assertIsNone(self.api_config.get_incremental_cursor())

    def test_legacy_test_connection_still_no_fake_success(self):
        self.api_config.save_config(self.base, TEST_KEY)
        result = self.api_config.test_connection()  # 旧方法语义不变
        self.assertFalse(result["ok"])
        self.assertIn("尚未配置真实接口", result["message"])

    def test_real_adapter_placeholder_rejects(self):
        # 【书面豁免 TP-API-001-R1】0.1.8 原断言：RealApiAdapter 占位抛
        # NotImplementedError。R1 已实现只读适配：未配置 Key 时抛 SyncError
        # （FORMAT，"API Key 未配置"）且绝不发出网络请求（安全防护保留）。
        # 豁免依据：TP-API-001-R1 任务书 §二；真实适配行为由
        # tests/test_real_api_tp001r1.py 本地桩服务专项覆盖。
        adapter = RealApiAdapter()
        self.assertFalse(adapter.simulated)
        with self.assertRaises(SyncError) as ctx:
            adapter.fetch_tasks()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertIn("API Key 未配置", str(ctx.exception))


# ---------------------------------------------------------------- ⑯⑰ UI 手动/自动同步（offscreen）

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QCoreApplication, Qt
    PYSIDE_AVAILABLE = True
except ImportError:
    PYSIDE_AVAILABLE = False

if PYSIDE_AVAILABLE:
    from taskpilot.ui.main_window import MainWindow

    def _pump(seconds=0.05):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.005)

    def _wait_until(predicate, timeout=8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            QCoreApplication.processEvents()
            time.sleep(0.01)
        return predicate()


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：UI HTTP 同步测试跳过（未验证）")
class UiHttpSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.server = MockPlatformServer(port=0, api_key=TEST_KEY, db_path=":memory:")
        self.server.start_background()
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "ui_http.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(DEMO_NODE)
        # 先保存模拟平台配置 → MainWindow 装配时即选 HttpMockApiAdapter
        ApiConfigService(self.repo).save_config(self.server.base_url, TEST_KEY)
        with patch_qmessagebox():
            self.win = MainWindow(self.repo)
            _pump(0.02)
        self.win.schedule_timer.stop()
        self.win.sync_timer.stop()

    def tearDown(self):
        self.win.schedule_timer.stop(); self.win.sync_timer.stop()
        self.win.scheduler_runner.stop(wait_ms=5000)
        self.win.sync_runner.stop(wait_ms=5000)
        self.win.deleteLater()
        _pump(0.05)
        self.server.stop()
        self.tmp.cleanup()

    def test_window_uses_http_adapter(self):
        self.assertIsInstance(self.win.sync.adapter, HttpMockApiAdapter)

    def test_mode_combo_and_banner(self):
        # 【书面豁免 TP-API-001-R1】0.1.8 原断言：真实模式下拉项禁用
        # （real_item.isEnabled()==False，占位未适配）。R1 真实只读适配已实现，
        # 下拉项启用；是否可切换仍由服务层门控（须地址+Key 齐备）。
        # 豁免依据：TP-API-001-R1 任务书 §二/§六。
        page = self.win.pages["sync"]
        page.refresh()
        self.assertEqual(page.api_mode.currentData(Qt.UserRole), "mock")
        model = page.api_mode.model()
        real_item = model.item(1)
        self.assertTrue(real_item.isEnabled())  # R1：真实只读模式可选
        self.assertIn("不是真实业务平台", page.mock_banner.text())  # mock 模式横幅保留

    def test_ui_manual_sync_via_http(self):
        self.win.switch_page("sync")
        page = self.win.pages["sync"]
        with patch_qmessagebox():
            self.win.manual_sync()
            self.assertTrue(_wait_until(lambda: not self.win._manual_sync_pending, timeout=10.0))
        self.assertTrue(page.sync_btn.isEnabled())
        self.assertIsNotNone(self.repo.find_external("MOCK-API-001"))
        self.assertEqual(len(self.repo.list_all()), 21)
        page.refresh_status()
        text = page.status_label.text()
        self.assertIn("获取 26", text)
        self.assertIn("新增 21", text)
        self.assertIn("模拟", text)
        self.assertNotIn("连接成功", text)

    def test_ui_auto_sync_via_timer(self):
        self.win.settings.set_sync_interval(5)  # 最小允许间隔
        self.win.sync_timer.setInterval(5000)
        self.win.sync_timer.start()
        try:
            # 等待整批 21 条全部入库（首条出现≠批次完成，避免时机竞态）
            self.assertTrue(_wait_until(lambda: len(self.repo.list_all()) >= 21, timeout=15.0))
        finally:
            self.win.sync_timer.stop()
        self.assertEqual(len(self.repo.list_all()), 21)
        self.assertIsNotNone(self.repo.find_external("MOCK-API-001"))

    def test_ui_test_connection_button_mock_http(self):
        page = self.win.pages["sync"]
        self.win.switch_page("sync")
        with patch.object(QMessageBox, "information") as info:
            page.test_connection()
            self.assertTrue(info.called)
            message = info.call_args[0][2]
            self.assertIn("模拟平台可达", message)
            self.assertNotIn(TEST_KEY, message)

    def test_ui_sync_error_shows_and_recovers(self):
        self.arm_fault_ui("server_error")
        with patch_qmessagebox():
            self.win.manual_sync()
            self.assertTrue(_wait_until(lambda: not self.win._manual_sync_pending, timeout=10.0))
        page = self.win.pages["sync"]
        page.refresh_status()
        self.assertIn("失败 1", page.status_label.text())
        self.assertEqual(len(self.repo.list_all()), 0)  # 失败不入库不崩溃
        with patch_qmessagebox():
            self.win.manual_sync()
            self.assertTrue(_wait_until(lambda: not self.win._manual_sync_pending, timeout=10.0))
        self.assertEqual(len(self.repo.list_all()), 21)  # 故障复位后恢复

    def arm_fault_ui(self, fault_type):
        status, _ = http_json("POST", self.server.base_url + "/api/v1/admin/fault",
                              TEST_KEY, {"type": fault_type, "times": 1})
        self.assertEqual(status, 200)


if PYSIDE_AVAILABLE:
    from contextlib import contextmanager
    from unittest.mock import patch

    @contextmanager
    def patch_qmessagebox():
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"), \
                patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            yield
else:  # 非 UI 环境占位（setUp 不会执行到）
    from contextlib import contextmanager

    @contextmanager
    def patch_qmessagebox():
        yield


if __name__ == "__main__":
    unittest.main()