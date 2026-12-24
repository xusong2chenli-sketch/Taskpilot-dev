"""TP-API-001-R1（0.1.8-R1）专项测试：真实 API 适配（B 类）与职位消息（C 类）。

真实性边界（必须遵守）：
- 本文件全部使用**本地桩 HTTP 服务**（127.0.0.1 随机端口）模拟 hnwb.net
  OpenAPI 的路径/鉴权/响应形态，**不是真实平台验证**；真实平台只读验证
  与 messages 脱敏样例取证另行执行（任务书 §八/§十，未完成项明确标记）。
- 全部任务/群/职位/Key 为虚构演示数据；Key 仅存在于测试内存与桩服务，
  不写入任何交付文档。
- 桩服务只实现 GET（只读）；任何非 GET 请求一律 405，适配器若发起写入
  请求会立即暴露。
- 运行环境要求：NO_PROXY="127.0.0.1,localhost"（本机系统代理会截获环回
  请求导致故障注入用例假失败；见测试报告环境说明）。

覆盖任务书 §八 B 类：X-Api-Key 请求头/列表解析/详情解析/群列表/群标签/
职位信息/错误状态（401/403/429/500/业务码90002/未知业务码/坏JSON/非对象/
超时/网络不可达）/分页与空数据/敏感字段脱敏/wxid 拒绝逻辑/空 Key 拒绝/
只读约束/DPAPI 安全存储与降级/模式门控与连接探测。
覆盖 §八 C 类：单职位/多职位/缺职位ID/职位不存在/职位接口失败/详情链接
生成/模板字段缺失/消息与职位ID对应/模板配置校验/非法 messages/
链接集中管理与小程序路径未验证标注。
"""
import base64
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from taskpilot.adapters.real_api_adapter import (
    HnwbReadonlyClient, RealApiAdapter, extract_list_payload)
from taskpilot.database import Database
from taskpilot.repository import TaskRepository
from taskpilot.services.api_config_service import (
    ApiConfigService, MODE_MOCK, MODE_REAL,
    STATE_REAL_CONFIGURED, STATE_CONNECTED_VERIFIED)
from taskpilot.services.group_mapping_service import GroupMappingService
from taskpilot.services.job_detail_url import (
    JobDetailUrlBuilder, JobDetailUrlError, MINIPROGRAM_DETAIL_PATH)
from taskpilot.services.job_info_service import (
    JobInfoService, parse_job_ids_from_detail, map_job_info)
from taskpilot.services.job_models import (
    JobInfo, JobMessageBuilder, JobMessageError, DEFAULT_JOB_MESSAGE_TEMPLATE,
    MISSING_FIELD_TEXT)
from taskpilot.services.node_service import NodeService
from taskpilot.services.security_store import protect_secret, unprotect_secret
from taskpilot.services.sync_service import SyncService, SyncError, SyncErrorKind

DEMO_NODE = "wxid_r1_demo_node"        # 虚构演示节点
TEST_KEY = "tp-r1-demo-key-001"        # 虚构测试 Key，非真实凭据
FUTURE = "2099-01-01T09:00:00"


def make_task_record(ext_id, wxid=DEMO_NODE, status="pending", **overrides):
    """真实平台任务列表原始记录（虚构数据）。

    R2 豁免调整（依据 TP-API-001-R2 §二/§五，见 docs 豁免记录）：
    - 列表**不含 message 字段**（禁止假设列表存在消息，R2 §二）；
    - 发送时间字段为 push_start_at（R2 §五.1；旧 send_time 为臆造键名）；
    - type=1 群任务（R2 §三）。消息由详情 messages/职位链路生成。
    """
    raw = {"id": ext_id, "title": f"R1演示任务{ext_id}", "wxid": wxid,
           "type": 1, "task_type": "job_send", "source": "openapi",
           "create_source": "web",
           "status": status, "to_wxids": ["wrR1ChatA", "wrR1ChatB"],
           "push_start_at": "2099-01-01T09:00:00+08:00",
           "created_at": "2026-12-01T10:00:00+08:00",
           "updated_at": "2026-12-01T10:00:00+08:00",
           "success_count": 0, "fail_count": 0}
    raw.update(overrides)
    return raw


def make_detail(ext_id, job_ids=None, messages=None):
    """任务详情响应 data（messages 为 JSON 字符串——任务书给定形态）。"""
    data = {"id": ext_id, "title": f"R1演示任务{ext_id}", "wxid": DEMO_NODE,
            "remark": "R1 演示备注（虚构）",
            "statistics": {"success": 0, "fail": 0}}
    if job_ids is not None:
        data["job_ids"] = job_ids
    if messages is not None:
        data["messages"] = messages
    return data


def make_job(job_id, **overrides):
    """职位原始记录（虚构；字段名待 OpenAPI 真实核对，见映射文档）。"""
    data = {"id": job_id, "name": f"演示职位{job_id}", "salary": "6000-8000元/月",
            "location": "合肥市高新区（虚构）",
            "description": f"演示职位描述{job_id}：负责示例工作（虚构内容）",
            "requirements": "演示招聘要求（虚构）"}
    data.update(overrides)
    return data


# ---------------------------------------------------------------- 本地桩服务

class _StubState:
    """桩服务共享状态（每用例独立实例）。"""

    def __init__(self):
        self.tasks = []                 # 任务列表原始记录
        self.details = {}               # ext_id -> detail data
        self.jobs = {}                  # job_id -> job data（缺失=不存在）
        self.groups = [
            {"id": 1, "chat_id": "wrR1ChatA", "name": "外部演示群A（虚构）",
             "owner": "wxid_owner_a", "owner_name": "演示群主A",
             "total": 120, "labelList": [{"id": 11, "name": "招聘群"}]},
            {"id": 2, "chat_id": "wrR1ChatB", "name": "外部演示群B（虚构）",
             "owner": "wxid_owner_b", "owner_name": "演示群主B",
             "total": 80, "labelList": []},
        ]
        self.labels = [{"id": 11, "name": "招聘群"}, {"id": 12, "name": "兼职群"}]
        self.fault = None               # (类型, 剩余次数, hang秒)
        self.requests = []              # (method, path, query字典, 是否带Key头)
        self.lock = threading.Lock()

    def arm(self, kind, times=1, hang=None):
        with self.lock:
            self.fault = [kind, times, hang]


class _StubHandler(BaseHTTPRequestHandler):
    server_version = "HnwbStub/1.0"

    def log_message(self, *args):  # 静默，避免测试输出噪声
        pass

    def _send(self, status, body=None, raw=None):
        data = raw if raw is not None else json.dumps(
            body if body is not None else {}, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        state = self.server.stub_state
        parsed = urllib.parse.urlparse(self.path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        has_key = self.headers.get("X-Api-Key") == TEST_KEY
        with state.lock:
            state.requests.append(("GET", parsed.path, dict(query), has_key))
            fault = None
            if state.fault and state.fault[1] > 0:
                fault = list(state.fault)
                state.fault[1] -= 1
        if fault:
            kind, _, hang = fault
            if hang:
                time.sleep(hang)
            if kind == "401":
                return self._send(401, {"code": 401, "message": "未授权（桩）"})
            if kind == "403":
                return self._send(403, {"code": 403, "message": "禁止访问（桩）"})
            if kind == "429":
                return self._send(429, {"code": 429, "message": "请求过于频繁（桩）"})
            if kind == "500":
                return self._send(500, {"code": 500, "message": "服务内部错误（桩）"})
            if kind == "90002":
                return self._send(200, {"code": 90002, "message": "密钥验证失败（桩）"})
            if kind == "biz":
                return self._send(200, {"code": 77777, "message": "未知业务错误（桩）"})
            if kind == "badjson":
                return self._send(200, raw=b"{not-valid-json")
            if kind == "notdict":
                return self._send(200, raw=b"[1,2,3]")
        if not has_key:
            return self._send(401, {"code": 401, "message": "缺少或错误的 X-Api-Key（桩）"})
        path = parsed.path
        if path == "/wxb-task/list":
            limit = int(query.get("limit", 20))
            offset = int(query.get("offset", 0))
            page = state.tasks[offset:offset + limit]
            return self._send(200, {"code": 0, "data": {"list": page}})
        if path == "/wxb-task/detail":
            detail = state.details.get(query.get("id", ""))
            if detail is None:
                return self._send(200, {"code": 40401, "message": "任务不存在（桩）"})
            return self._send(200, {"code": 0, "data": detail})
        if path == "/qwb/group-list":
            return self._send(200, {"code": 0, "data": {"list": state.groups}})
        if path == "/qwb/group-label/list":
            return self._send(200, {"code": 0, "data": {"list": state.labels}})
        if path == "/job/info":
            job = state.jobs.get(query.get("id", ""))
            if job is None:
                return self._send(200, {"code": 40402, "message": "职位不存在（桩）"})
            return self._send(200, {"code": 0, "data": job})
        return self._send(404, {"code": 404, "message": "未知路径（桩）"})

    def _reject_write(self):
        state = self.server.stub_state
        with state.lock:
            state.requests.append((self.command, urllib.parse.urlparse(self.path).path,
                                   {}, self.headers.get("X-Api-Key") == TEST_KEY))
        self._send(405, {"code": 405, "message": "本阶段只读：写入方法被拒绝（桩）"})

    do_POST = _reject_write
    do_PUT = _reject_write
    do_DELETE = _reject_write
    do_PATCH = _reject_write


class RealApiStubBase(unittest.TestCase):
    """每用例独立桩服务（随机端口）+ 独立 TaskPilot 临时库。"""

    def setUp(self):
        # 环回直连：本机系统代理会截获 127.0.0.1 请求（502 假失败）
        os.environ["NO_PROXY"] = "127.0.0.1,localhost"
        os.environ["no_proxy"] = "127.0.0.1,localhost"
        self.state = _StubState()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
        self.httpd.stub_state = self.state
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        # TP-API-002 豁免调整（对齐 R3 sxjob 模式，见 docs/测试豁免记录_TP-API-002.md）：
        # hnwb 客户端新增 429/5xx/超时退避重试（生产默认 max_retries=3）；本基类
        # 客户端显式 max_retries=0，保留既有"单次故障→错误分类"断言语义。
        # 重试/退避与分页保护专项测试见 tests/test_tp_api_002.py。
        self.client = HnwbReadonlyClient(self.base, TEST_KEY, timeout=5, max_retries=0)
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "tp.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(DEMO_NODE)
        self.api_config = ApiConfigService(self.repo)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    def make_adapter(self, page_limit=20):
        # R2：注入 repo（群映射/职位快照）；detail_interval=0 测试免请求间隔等待
        # R3：list_interval=0 同理（列表页间节流专项见 tests/test_tp001r3.py；
        # 夹具调整豁免见 docs/测试豁免记录_TP-API-001-R3.md）
        return RealApiAdapter(self.base, TEST_KEY, timeout=5, page_limit=page_limit,
                              repo=self.repo, detail_interval=0, list_interval=0)

    def seed_task_details(self, ext_ids, job_ids=("2286",)):
        """R2：为列表任务注册详情与职位桩（消息经职位链路真实生成，不臆造）。"""
        for ext_id in ext_ids:
            self.state.details[ext_id] = make_detail(ext_id, job_ids=list(job_ids))
        for job_id in job_ids:
            self.state.jobs.setdefault(job_id, make_job(job_id))

    def make_sync(self, adapter=None):
        return SyncService(self.repo, adapter=adapter or self.make_adapter(),
                           node_service=self.node, api_config=self.api_config)

    def job_service(self, simulated=False):
        return JobInfoService(client=self.client, simulated=simulated, repo=self.repo)


# ---------------------------------------------------------------- B：请求与鉴权

class RequestAuthTests(RealApiStubBase):
    def test_api_key_in_header_not_url(self):
        self.state.tasks = [make_task_record("R1-AUTH-1")]
        self.client.task_list(limit=5, offset=0)
        method, path, query, has_key = self.state.requests[-1]
        self.assertEqual(method, "GET")
        self.assertEqual(path, "/wxb-task/list")
        self.assertTrue(has_key)                       # X-Api-Key 请求头
        self.assertNotIn(TEST_KEY, json.dumps(query))  # Key 绝不进 URL
        self.assertNotIn("api_key", query)
        self.assertNotIn("key", query)

    def test_wrong_key_http_401_auth(self):
        client = HnwbReadonlyClient(self.base, "wrong-key", timeout=5)
        with self.assertRaises(SyncError) as ctx:
            client.task_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.AUTH)
        self.assertNotIn(TEST_KEY, str(ctx.exception))

    def test_business_90002_auth(self):
        self.state.arm("90002")
        with self.assertRaises(SyncError) as ctx:
            self.client.task_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.AUTH)
        self.assertIn("90002", str(ctx.exception))

    def test_empty_key_adapter_refuses_without_request(self):
        adapter = RealApiAdapter(self.base, "", timeout=5)
        with self.assertRaises(SyncError) as ctx:
            adapter.fetch_tasks()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertIn("API Key 未配置", str(ctx.exception))
        self.assertEqual(self.state.requests, [])  # 绝不向平台发空鉴权请求

    def test_empty_key_client_job_info_refuses(self):
        client = HnwbReadonlyClient(self.base, "", timeout=5)
        with self.assertRaises(SyncError) as ctx:
            client.job_info("")
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertEqual(self.state.requests, [])

    def test_readonly_get_only(self):
        self.state.tasks = [make_task_record("R1-RO-1")]
        self.state.details["R1-RO-1"] = make_detail("R1-RO-1", job_ids=["2286"])
        self.state.jobs["2286"] = make_job("2286")
        self.client.task_list()
        self.client.task_detail("R1-RO-1")
        self.client.group_list()
        self.client.group_label_list()
        self.client.job_info("2286")
        self.assertTrue(all(m == "GET" for m, _, _, _ in self.state.requests))
        self.assertEqual(len(self.state.requests), 5)

    def test_health_check_ok_and_auth_failure(self):
        self.state.tasks = [make_task_record("R1-HC-1")]
        ok = self.client.health_check()
        self.assertTrue(ok["ok"])
        self.assertFalse(ok["simulated"])
        self.state.arm("401")
        bad = self.client.health_check()
        self.assertFalse(bad["ok"])
        self.assertIn("鉴权失败", bad["message"])


# ---------------------------------------------------------------- B：错误矩阵

class ErrorMatrixTests(RealApiStubBase):
    def _expect_kind(self, fault, kind, fragment=None):
        self.state.arm(fault)
        with self.assertRaises(SyncError) as ctx:
            self.client.task_list()
        self.assertEqual(ctx.exception.kind, kind)
        if fragment:
            self.assertIn(fragment, str(ctx.exception))

    def test_http_403_auth(self):
        self._expect_kind("403", SyncErrorKind.AUTH)

    def test_http_429_rate_limit(self):
        self._expect_kind("429", SyncErrorKind.SERVER, "429")

    def test_http_500_server(self):
        self._expect_kind("500", SyncErrorKind.SERVER)

    def test_unknown_business_code_server(self):
        self._expect_kind("biz", SyncErrorKind.SERVER, "77777")

    def test_bad_json_format(self):
        self._expect_kind("badjson", SyncErrorKind.FORMAT, "非法 JSON")

    def test_non_object_payload_format(self):
        self._expect_kind("notdict", SyncErrorKind.FORMAT)

    def test_timeout_network(self):
        self.state.arm("500", times=1, hang=1.5)
        # TP-API-002 豁免：显式 max_retries=0 保留单次超时→NETWORK 分类断言
        # （默认重试下首次超时会被重试恢复；重试后成功专项见 test_tp_api_002.py）
        client = HnwbReadonlyClient(self.base, TEST_KEY, timeout=0.3, max_retries=0)
        with self.assertRaises(SyncError) as ctx:
            client.task_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.NETWORK)
        self.assertIn("超时", str(ctx.exception))

    def test_unreachable_network(self):
        # 关闭桩服务后直连环回（NO_PROXY 保证不被系统代理截获成 502）
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        with self.assertRaises(SyncError) as ctx:
            self.client.task_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.NETWORK)

    def test_error_message_no_key_leak(self):
        self.state.arm("500")
        with self.assertRaises(SyncError) as ctx:
            self.client.task_list()
        self.assertNotIn(TEST_KEY, str(ctx.exception))

    def test_task_detail_missing_id_format(self):
        with self.assertRaises(SyncError) as ctx:
            self.client.task_detail("  ")
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertEqual(self.state.requests, [])

    def test_task_not_found_business_error(self):
        with self.assertRaises(SyncError) as ctx:
            self.client.task_detail("R1-NOT-EXIST")
        self.assertEqual(ctx.exception.kind, SyncErrorKind.SERVER)
        self.assertIn("40401", str(ctx.exception))


# ---------------------------------------------------------------- B：列表/分页/映射

class TaskListMappingTests(RealApiStubBase):
    def test_list_parse_and_field_mapping(self):
        raw = make_task_record("R1-MAP-1", success_count=3, fail_count=1)
        self.state.tasks = [raw]
        self.seed_task_details(["R1-MAP-1"])  # R2：消息来自详情职位链路
        records = self.make_adapter().fetch_tasks()
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["external_task_id"], "R1-MAP-1")
        self.assertEqual(rec["title"], raw["title"])
        self.assertEqual(rec["wxid"], DEMO_NODE)
        # R2 豁免：未映射群绝不进 group_name（旧断言取首个标识已废止）
        self.assertEqual(rec["group_name"], "")
        self.assertEqual(rec["to_wxids_list"], ["wrR1ChatA", "wrR1ChatB"])
        self.assertIn("未映射", rec["force_paused_reason"])
        # R2：消息由职位链路生成，绝不取自列表
        self.assertIn("演示职位2286", rec["message"])
        self.assertEqual(rec["source"], "api")
        # ExternalTask.to_record() 约定：external_created/updated_at → created_at/updated_at
        self.assertEqual(rec["created_at"], raw["created_at"])
        self.assertEqual(rec["updated_at"], raw["updated_at"])
        self.assertIn("raw", rec)
        self.assertEqual(rec["raw"]["to_wxids"], ["wrR1ChatA", "wrR1ChatB"])
        self.assertEqual(rec["raw"]["success_count"], 3)  # 其他原始字段保留
        # push_start_at 带时区 → 本地 naive
        self.assertRegex(rec["scheduled_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")

    def test_pagination_aggregation(self):
        self.state.tasks = [make_task_record(f"R1-PAGE-{i}") for i in range(5)]
        self.seed_task_details([f"R1-PAGE-{i}" for i in range(5)])
        adapter = self.make_adapter(page_limit=2)
        records = adapter.fetch_tasks()
        self.assertEqual(len(records), 5)
        list_calls = [r for r in self.state.requests if r[1] == "/wxb-task/list"]
        self.assertEqual([q["offset"] for _, _, q, _ in list_calls], ["0", "2", "4"])
        self.assertTrue(all(q["limit"] == "2" for _, _, q, _ in list_calls))

    def test_empty_list(self):
        records = self.make_adapter().fetch_tasks()
        self.assertEqual(records, [])

    def test_null_wxid_kept_none(self):
        self.state.tasks = [make_task_record("R1-NULL-1", wxid=None)]
        self.seed_task_details(["R1-NULL-1"])
        records = self.make_adapter().fetch_tasks()
        # R2：详情不得把列表 NULL wxid 回填成可执行值（NULL 语义保留，引擎拒绝）
        self.assertIsNone(records[0]["wxid"])

    def test_non_dict_item_not_drop_batch(self):
        self.state.tasks = [make_task_record("R1-OK-1"), "坏记录"]
        self.seed_task_details(["R1-OK-1"])
        records = self.make_adapter().fetch_tasks()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[1], {})  # 单条异常不丢批，引擎记格式错误

    def test_incremental_not_claimed(self):
        adapter = self.make_adapter()
        self.assertFalse(adapter.supports_incremental)
        self.state.tasks = [make_task_record("R1-INC-1")]
        self.seed_task_details(["R1-INC-1"])
        adapter.fetch_tasks()
        self.assertIsNone(adapter.last_max_updated_at)  # 增量规则未验证不推游标

    def test_extract_list_payload_conservative(self):
        self.assertEqual(extract_list_payload({"data": {"list": [1]}}, "data"), [1])
        self.assertEqual(extract_list_payload({"rows": [2]}, "data", "rows"), [2])
        with self.assertRaises(SyncError) as ctx:
            extract_list_payload({"unknown": [3]}, "data", "list")
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)

    def test_simulated_flag_false(self):
        adapter = self.make_adapter()
        self.assertFalse(adapter.simulated)
        self.assertEqual(adapter.name, "real")


# ---------------------------------------------------------------- B：同步引擎联动

class SyncEngineRealTests(RealApiStubBase):
    def test_sync_now_real_inserts_and_stats(self):
        self.state.tasks = [make_task_record("R1-SYNC-1")]
        self.seed_task_details(["R1-SYNC-1"])
        sync = self.make_sync()
        result = sync.sync_now()
        self.assertEqual(result["inserted"], 1)
        self.assertEqual(result["fetched"], 1)
        self.assertFalse(result["simulated"])  # 真实适配器不标模拟
        row = self.repo.find_external("R1-SYNC-1")
        self.assertIsNotNone(row)
        # R2 豁免：双群未映射 → paused 待处理（不可调度），不再直接 pending
        self.assertEqual(row["status"], "paused")
        self.assertEqual(result["inserted_paused"], 1)

    def test_wxid_mismatch_rejected(self):
        self.state.tasks = [make_task_record("R1-WX-1", wxid="wxid_other_node")]
        self.seed_task_details(["R1-WX-1"])
        result = self.make_sync().sync_now()
        self.assertEqual(result["inserted"], 0)
        self.assertEqual(result["skipped_wxid_mismatch"], 1)
        self.assertIsNone(self.repo.find_external("R1-WX-1"))

    def test_wxid_empty_and_null_rejected(self):
        self.state.tasks = [make_task_record("R1-WXE-1", wxid=""),
                            make_task_record("R1-WXN-1", wxid=None),
                            make_task_record("R1-WXS-1", wxid="   ")]
        self.seed_task_details(["R1-WXE-1", "R1-WXN-1", "R1-WXS-1"])
        result = self.make_sync().sync_now()
        self.assertEqual(result["inserted"], 0)
        self.assertEqual(result["skipped_wxid_empty"], 3)

    def test_duplicate_dedup(self):
        self.state.tasks = [make_task_record("R1-DUP-1")]
        self.seed_task_details(["R1-DUP-1"])
        sync = self.make_sync()
        first = sync.sync_now()
        second = sync.sync_now()
        self.assertEqual(first["inserted"], 1)
        self.assertEqual(second["inserted"], 0)
        self.assertEqual(second["skipped_duplicate"], 1)

    def test_unknown_external_status_paused(self):
        self.state.tasks = [make_task_record("R1-ST-1", status="some_unknown_state")]
        self.seed_task_details(["R1-ST-1"])
        self.make_sync().sync_now()
        row = self.repo.find_external("R1-ST-1")
        self.assertEqual(row["status"], "paused")  # 保守映射：未知→paused 不执行
        self.assertIn("未知外部状态", row.get("sync_error") or "")

    def test_known_status_mapping(self):
        self.state.tasks = [make_task_record("R1-ST-2", status="completed"),
                            make_task_record("R1-ST-3", status="cancelled")]
        self.seed_task_details(["R1-ST-2", "R1-ST-3"])
        self.make_sync().sync_now()
        self.assertEqual(self.repo.find_external("R1-ST-2")["status"], "completed")
        self.assertEqual(self.repo.find_external("R1-ST-3")["status"], "cancelled")

    def test_raw_redacted_no_credentials(self):
        self.state.tasks = [make_task_record("R1-RED-1", api_key="SHOULD-NOT-STORE",
                                             token="SHOULD-NOT-STORE-T")]
        self.seed_task_details(["R1-RED-1"])
        self.make_sync().sync_now()
        meta = self.repo.get_external_meta("R1-RED-1")
        self.assertIsNotNone(meta)
        self.assertNotIn("SHOULD-NOT-STORE", meta["raw_json"])
        self.assertNotIn("api_key", meta["raw_json"])
        self.assertNotIn("token", meta["raw_json"])
        self.assertIn("已移除凭据类字段", meta["redact_note"])

    def test_missing_group_or_message_pending_paused(self):
        """R2 豁免重写（原 test_missing_group_or_message_format_error）：
        列表本无 message 字段；缺目标群/缺消息不再按格式错误拒收，
        而是 paused 待处理入库并明确记录原因（R2 §二/§三），绝不进入调度。"""
        self.state.tasks = [make_task_record("R1-FMT-1", to_wxids=[]),
                            make_task_record("R1-FMT-2", to_wxids=[])]
        self.seed_task_details(["R1-FMT-1", "R1-FMT-2"])
        # R1-FMT-2 详情无职位 → 消息生成失败同样安全暂停，不伪造消息
        self.state.details["R1-FMT-2"] = make_detail(
            "R1-FMT-2", messages=json.dumps({"text": "无职位内容（虚构）"}))
        result = self.make_sync().sync_now()
        self.assertEqual(result["inserted"], 2)
        self.assertEqual(result["inserted_paused"], 2)
        self.assertEqual(result["skipped_format"], 0)
        for ext_id in ("R1-FMT-1", "R1-FMT-2"):
            row = self.repo.find_external(ext_id)
            self.assertEqual(row["status"], "paused")
            self.assertTrue(row.get("sync_error"))

    def test_network_failure_keeps_existing_tasks(self):
        self.state.tasks = [make_task_record("R1-KEEP-1")]
        self.seed_task_details(["R1-KEEP-1"])
        sync = self.make_sync()
        sync.sync_now()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        result = sync.sync_now()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["errors"][0]["kind"], "network")
        self.assertIsNotNone(self.repo.find_external("R1-KEEP-1"))  # 失败不破坏已有任务


# ---------------------------------------------------------------- B：群/标签/映射服务

class GroupEndpointsTests(RealApiStubBase):
    def test_group_list_parse(self):
        payload = self.client.group_list()
        items = extract_list_payload(payload, "data", "list", "rows", "groups", "items")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["chat_id"], "wrR1ChatA")
        self.assertEqual(items[0]["owner_name"], "演示群主A")
        self.assertEqual(items[0]["total"], 120)
        self.assertEqual(items[0]["labelList"][0]["name"], "招聘群")

    def test_group_label_list_parse(self):
        payload = self.client.group_label_list()
        items = extract_list_payload(payload, "data", "list", "rows", "labels", "items")
        self.assertEqual([one["name"] for one in items], ["招聘群", "兼职群"])

    def test_cache_groups_and_labels(self):
        service = GroupMappingService(self.repo)
        out = service.cache_groups(self.client.group_list())
        self.assertTrue(out["ok"])
        self.assertEqual(out["count"], 2)
        self.assertIsNotNone(out["cached_at"])
        groups = service.cached_groups()
        self.assertEqual(groups[0]["chat_id"], "wrR1ChatA")
        self.assertEqual(groups[0]["labels"], ["招聘群"])
        out2 = service.cache_labels(self.client.group_label_list())
        self.assertTrue(out2["ok"])
        self.assertEqual(len(service.cached_labels()), 2)
        # 缓存持久化（重启保留）：新服务实例同库读取
        again = GroupMappingService(self.repo)
        self.assertEqual(len(again.cached_groups()), 2)

    def test_cache_bad_structure_explicit_error(self):
        service = GroupMappingService(self.repo)
        out = service.cache_groups({"code": 0, "unexpected": 1})
        self.assertFalse(out["ok"])
        self.assertTrue(out["errors"])
        self.assertEqual(service.cached_groups(), [])  # 不猜测结构、不写坏缓存

    def test_mapping_requires_manual_confirm(self):
        service = GroupMappingService(self.repo)
        service.cache_groups(self.client.group_list())
        # 拉取群列表绝不自动生成映射
        name, status = service.resolve_chat_id("wrR1ChatA")
        self.assertIsNone(name)
        self.assertEqual(status, "unmapped")
        service.set_mapping("wrR1ChatA", "本机企微演示群（虚构）")
        name, status = service.resolve_chat_id("wrR1ChatA")
        self.assertEqual(name, "本机企微演示群（虚构）")
        self.assertEqual(status, "mapped")
        # 未映射的另一个 chat_id 不受影响（绝不自动等同）
        name2, status2 = service.resolve_chat_id("wrR1ChatB")
        self.assertIsNone(name2)
        self.assertEqual(status2, "unmapped")

    def test_mapping_validation_and_remove(self):
        service = GroupMappingService(self.repo)
        with self.assertRaises(ValueError):
            service.set_mapping("", "群名")
        with self.assertRaises(ValueError):
            service.set_mapping("wrR1ChatA", "  ")
        service.set_mapping("wrR1ChatA", "群A")
        service.set_mapping("wrR1ChatA", "群A改")  # 覆盖记旧值
        log = service.operation_log()
        self.assertEqual(log[-1]["operation"], "修改映射")
        self.assertEqual(log[-1]["from_value"], "群A")
        service.remove_mapping("wrR1ChatA")
        self.assertEqual(service.resolve_chat_id("wrR1ChatA"), (None, "unmapped"))
        with self.assertRaises(ValueError):
            service.remove_mapping("wrR1ChatA")  # 不存在明确报错

    def test_to_wxids_not_auto_equated_in_sync(self):
        """R2 豁免：外部群标识绝不进 group_name（旧断言"线索保留"已废止）。
        未映射 → 待处理暂停；外部标识完整保留在快照 raw 供人工映射。"""
        self.state.tasks = [make_task_record("R1-GROUP-1")]
        self.seed_task_details(["R1-GROUP-1"])
        self.make_sync().sync_now()
        row = self.repo.find_external("R1-GROUP-1")
        self.assertEqual(row["group_name"], "")  # 绝不自动等同本机企微群名
        self.assertEqual(row["status"], "paused")
        meta = self.repo.get_external_meta("R1-GROUP-1")
        self.assertIn("wrR1ChatA", meta["raw_json"])  # 外部标识保留供人工映射
        service = GroupMappingService(self.repo)
        self.assertEqual(service.resolve_chat_id("wrR1ChatA"), (None, "unmapped"))


# ---------------------------------------------------------------- B：安全存储/模式门控

class SecurityStoreTests(unittest.TestCase):
    def test_protect_unprotect_roundtrip(self):
        secret = "tp-r1-demo-secret-xyz"
        stored, encrypted = protect_secret(secret)
        if sys.platform == "win32":
            self.assertTrue(encrypted)
            self.assertNotEqual(stored, secret)  # 密文≠原文
            plain, ok = unprotect_secret(stored, encrypted)
            self.assertTrue(ok)
            self.assertEqual(plain, secret)
        else:
            self.assertFalse(encrypted)  # 非 Windows 如实降级
            self.assertEqual(unprotect_secret(stored, encrypted), (secret, True))

    def test_empty_secret(self):
        self.assertEqual(protect_secret(""), ("", False))
        self.assertEqual(unprotect_secret("", True), ("", True))

    def test_corrupt_cipher_returns_failure_not_cipher(self):
        if sys.platform != "win32":
            self.skipTest("DPAPI 仅 Windows")
        bogus = base64.b64encode(b"not-a-dpapi-blob").decode("ascii")
        plain, ok = unprotect_secret(bogus, True)
        self.assertFalse(ok)
        self.assertEqual(plain, "")  # 绝不返回密文冒充 Key

    def test_plaintext_passthrough(self):
        self.assertEqual(unprotect_secret("plain-key", False), ("plain-key", True))


class ApiConfigModeTests(RealApiStubBase):
    def test_real_mode_requires_config(self):
        with self.assertRaises(ValueError):
            self.api_config.set_api_mode(MODE_REAL)  # 未配置拒绝
        self.api_config.save_config(self.base, TEST_KEY)
        config = self.api_config.set_api_mode(MODE_REAL)
        self.assertEqual(config["api_mode"], MODE_REAL)
        self.assertEqual(config["connection_state"], STATE_REAL_CONFIGURED)
        self.assertIsNone(config["incremental_cursor"])

    def test_invalid_mode_rejected(self):
        with self.assertRaises(ValueError):
            self.api_config.set_api_mode("write")  # 只读阶段不存在写入模式

    def test_key_encrypted_at_rest_on_windows(self):
        self.api_config.save_config(self.base, TEST_KEY)
        raw = self.repo.get_setting("api_config")
        self.assertNotIn(TEST_KEY, raw)  # 落盘不含明文 Key（Windows DPAPI）
        config = self.api_config.get_config()
        self.assertEqual(config["api_key"], TEST_KEY)  # 读取解密回填
        if sys.platform == "win32":
            self.assertTrue(config["key_encrypted"])

    def test_key_decrypt_failure_flagged(self):
        if sys.platform != "win32":
            self.skipTest("DPAPI 仅 Windows")
        self.api_config.save_config(self.base, TEST_KEY)
        # 模拟换机/损坏：篡改密文
        stored = json.loads(self.repo.get_setting("api_config"))
        stored["api_key"] = base64.b64encode(b"broken").decode("ascii")
        self.repo.set_setting("api_config", json.dumps(stored))
        config = self.api_config.get_config()
        self.assertTrue(config["key_decrypt_failed"])
        self.assertEqual(config["api_key"], "")  # 不返回密文冒充 Key

    def test_real_connection_probe_upgrades_state(self):
        self.state.tasks = [make_task_record("R1-CONN-1")]
        self.api_config.save_config(self.base, TEST_KEY)
        self.api_config.set_api_mode(MODE_REAL)
        result = self.api_config.test_real_connection()
        self.assertTrue(result["ok"])
        self.assertFalse(result["simulated"])
        self.assertEqual(self.api_config.get_config()["connection_state"],
                         STATE_CONNECTED_VERIFIED)

    def test_real_connection_auth_failure_no_upgrade(self):
        self.state.arm("90002")
        self.api_config.save_config(self.base, TEST_KEY)
        self.api_config.set_api_mode(MODE_REAL)
        result = self.api_config.test_real_connection()
        self.assertFalse(result["ok"])
        self.assertEqual(self.api_config.get_config()["connection_state"],
                         STATE_REAL_CONFIGURED)  # 失败不升级、不伪造成功

    def test_real_connection_unconfigured_no_request(self):
        result = self.api_config.test_real_connection()
        self.assertFalse(result["ok"])
        self.assertEqual(self.state.requests, [])  # 未配置不发请求

    def test_legacy_test_connection_semantics_kept(self):
        result = self.api_config.test_connection()
        self.assertFalse(result["ok"])
        self.assertIn("尚未配置真实接口", result["message"])


# ---------------------------------------------------------------- C：职位 ID 解析

class JobIdParseTests(unittest.TestCase):
    def test_top_level_job_ids(self):
        out = parse_job_ids_from_detail({"job_ids": ["2286"], "extra_job_ids": ["2287"]})
        self.assertEqual(out["job_ids"], ["2286", "2287"])
        self.assertIn("detail.job_ids", out["sources"])
        self.assertEqual(out["errors"], [])

    def test_messages_json_string_nested(self):
        messages = json.dumps({"type": "job_card", "content": {"job_id": 2286}},
                              ensure_ascii=False)
        out = parse_job_ids_from_detail({"messages": messages})
        self.assertEqual(out["job_ids"], ["2286"])
        self.assertTrue(any("messages" in s for s in out["sources"]))

    def test_messages_job_ids_array(self):
        messages = json.dumps({"job_ids": [2286, "2287", 2286]})
        out = parse_job_ids_from_detail({"messages": messages})
        self.assertEqual(out["job_ids"], ["2286", "2287"])  # 去重保序、数字化字符串

    def test_messages_invalid_json_explicit_error(self):
        out = parse_job_ids_from_detail({"messages": "{broken"})
        self.assertEqual(out["job_ids"], [])
        self.assertTrue(any("不是合法 JSON" in e for e in out["errors"]))

    def test_no_job_id_explicit_error_no_guess(self):
        out = parse_job_ids_from_detail({"messages": json.dumps({"text": "你好", "id": 999})})
        self.assertEqual(out["job_ids"], [])  # 无关 id 键不猜测
        self.assertTrue(any("未发现职位 ID" in e for e in out["errors"]))

    def test_messages_wrong_type_error(self):
        out = parse_job_ids_from_detail({"messages": 12345})
        self.assertEqual(out["job_ids"], [])
        self.assertTrue(any("类型非法" in e for e in out["errors"]))

    def test_top_level_priority_and_dedup(self):
        out = parse_job_ids_from_detail({
            "job_ids": ["2286"],
            "messages": json.dumps({"job_id": "2286", "extra_job_ids": ["2288"]})})
        self.assertEqual(out["job_ids"], ["2286", "2288"])


# ---------------------------------------------------------------- C：链接生成

class JobDetailUrlTests(unittest.TestCase):
    def test_web_url_format(self):
        builder = JobDetailUrlBuilder()
        self.assertEqual(builder.build("2286"), "https://www.hnwb.net/job/2286")
        self.assertEqual(builder.build(2286), "https://www.hnwb.net/job/2286")

    def test_invalid_job_id_rejected(self):
        builder = JobDetailUrlBuilder()
        for bad in ("", "  ", "../etc", "a b", "2286?x=1", "2286/../../"):
            with self.assertRaises(JobDetailUrlError):
                builder.build(bad)

    def test_miniprogram_path_unverified(self):
        builder = JobDetailUrlBuilder()
        out = builder.build_miniprogram_path("2286")
        self.assertEqual(out["path"], MINIPROGRAM_DETAIL_PATH)
        self.assertEqual(out["query"], {"id": "2286"})
        self.assertFalse(out["verified"])  # 未验证绝不宣称可用
        self.assertIn("未", out["note"])

    def test_template_requires_placeholder(self):
        with self.assertRaises(JobDetailUrlError):
            JobDetailUrlBuilder(web_path_template="/job/fixed")

    def test_custom_template_centralized(self):
        builder = JobDetailUrlBuilder(site_base="https://example.com",
                                      web_path_template="/positions/{job_id}")
        self.assertEqual(builder.build("A-1_b"), "https://example.com/positions/A-1_b")


# ---------------------------------------------------------------- C：消息生成

class JobMessageTests(RealApiStubBase):
    def setUp(self):
        super().setUp()
        self.state.jobs["2286"] = make_job("2286")
        self.state.jobs["2287"] = make_job("2287")

    def test_single_job_message(self):
        detail = make_detail("R1-JOB-1", job_ids=["2286"])
        out = self.job_service().build_task_message(detail)
        self.assertTrue(out["ok"])
        self.assertFalse(out["simulated"])
        self.assertIn("演示职位2286", out["message"])
        self.assertIn("6000-8000元/月", out["message"])
        self.assertIn("https://www.hnwb.net/job/2286", out["message"])
        self.assertEqual(out["job_ids"], ["2286"])
        self.assertEqual(out["detail_urls"], {"2286": "https://www.hnwb.net/job/2286"})
        self.assertEqual(len(out["jobs"]), 1)  # 职位信息与链接分别保存
        self.assertEqual(out["jobs"][0].job_id, "2286")

    def test_multi_job_all_present(self):
        detail = make_detail("R1-JOB-2", job_ids=["2286", "2287"])
        out = self.job_service().build_task_message(detail)
        self.assertTrue(out["ok"])
        self.assertIn("演示职位2286", out["message"])
        self.assertIn("演示职位2287", out["message"])  # 多职位不静默丢失
        self.assertEqual(out["job_ids"], ["2286", "2287"])
        self.assertEqual(set(out["detail_urls"]), {"2286", "2287"})
        self.assertIn(JobMessageBuilder.MULTI_JOB_SEPARATOR.strip(), out["message"])

    def test_missing_job_id_refused(self):
        detail = make_detail("R1-JOB-3", messages=json.dumps({"text": "无职位"}))
        out = self.job_service().build_task_message(detail)
        self.assertFalse(out["ok"])
        self.assertEqual(out["message"], "")  # 不生成虚假内容
        self.assertTrue(out["errors"])

    def test_job_not_found_explicit_error(self):
        detail = make_detail("R1-JOB-4", job_ids=["9999"])
        out = self.job_service().build_task_message(detail)
        self.assertFalse(out["ok"])
        self.assertTrue(any("9999" in e and "获取失败" in e for e in out["errors"]))
        self.assertEqual(out["message"], "")

    def test_job_api_failure_explicit_error(self):
        self.state.arm("500")
        detail = make_detail("R1-JOB-5", job_ids=["2286"])
        out = self.job_service().build_task_message(detail)
        self.assertFalse(out["ok"])
        self.assertTrue(any("server" in e for e in out["errors"]))

    def test_partial_multi_job_failure_rejects_all(self):
        detail = make_detail("R1-JOB-6", job_ids=["2286", "9999"])
        out = self.job_service().build_task_message(detail)
        self.assertFalse(out["ok"])  # 任一失败明确拒绝，不产出部分消息
        self.assertEqual(out["message"], "")
        self.assertEqual(len(out["jobs"]), 1)  # 已获取的保留供追溯

    def test_missing_fields_marked_not_fabricated(self):
        self.state.jobs["2286"] = make_job("2286", salary="", location="")
        detail = make_detail("R1-JOB-7", job_ids=["2286"])
        out = self.job_service().build_task_message(detail)
        self.assertTrue(out["ok"])
        self.assertIn(MISSING_FIELD_TEXT, out["message"])  # 缺失明确标注
        self.assertEqual(out["jobs"][0].missing_fields(), ["salary", "location"])

    def test_message_job_id_correspondence(self):
        detail = make_detail("R1-JOB-8", job_ids=["2287", "2286"])
        out = self.job_service().build_task_message(detail)
        parts = out["message"].split(JobMessageBuilder.MULTI_JOB_SEPARATOR)
        self.assertIn("演示职位2287", parts[0])  # 顺序与职位 ID 一一对应
        self.assertIn("/job/2287", parts[0])
        self.assertIn("演示职位2286", parts[1])
        self.assertIn("/job/2286", parts[1])

    def test_messages_string_end_to_end(self):
        messages = json.dumps({"card": {"job_id": "2286"}}, ensure_ascii=False)
        detail = make_detail("R1-JOB-9", messages=messages)
        self.state.details["R1-JOB-9"] = detail
        payload = self.client.task_detail("R1-JOB-9")
        data = payload["data"]
        out = self.job_service().build_task_message(data)
        self.assertTrue(out["ok"])
        self.assertIn("演示职位2286", out["message"])

    def test_simulated_source_flagged(self):
        class SimClient:
            def job_info(self, job_id):
                return {"code": 0, "data": make_job(job_id)}
        service = JobInfoService(client=SimClient(), simulated=True, repo=self.repo)
        out = service.build_task_message({"job_ids": ["2286"]})
        self.assertTrue(out["ok"])
        self.assertTrue(out["simulated"])  # 模拟源必须标注
        self.assertTrue(out["jobs"][0].simulated)

    def test_map_job_info_redacts_credentials(self):
        raw = {"code": 0, "data": dict(make_job("2286"), api_key="LEAK", token="LEAK-T")}
        job = map_job_info(raw)
        self.assertNotIn("api_key", job.raw)
        self.assertNotIn("token", job.raw)
        self.assertEqual(job.job_id, "2286")


class TemplateConfigTests(RealApiStubBase):
    def test_default_template(self):
        builder = JobMessageBuilder(repo=self.repo)
        self.assertEqual(builder.get_template(), DEFAULT_JOB_MESSAGE_TEMPLATE)

    def test_configure_and_persist(self):
        builder = JobMessageBuilder(repo=self.repo)
        builder.configure_template("【招聘】{name} {salary} 详情:{url}")
        again = JobMessageBuilder(repo=self.repo)  # 重启保留
        self.assertEqual(again.get_template(), "【招聘】{name} {salary} 详情:{url}")
        self.state.jobs["2286"] = make_job("2286")
        out = self.job_service().build_task_message({"job_ids": ["2286"]})
        self.assertTrue(out["ok"])
        self.assertTrue(out["message"].startswith("【招聘】演示职位2286"))

    def test_unknown_placeholder_rejected(self):
        builder = JobMessageBuilder(repo=self.repo)
        with self.assertRaises(ValueError):
            builder.configure_template("{name} {unknown_field}")
        self.assertEqual(builder.get_template(), DEFAULT_JOB_MESSAGE_TEMPLATE)

    def test_empty_template_rejected(self):
        builder = JobMessageBuilder(repo=self.repo)
        with self.assertRaises(ValueError):
            builder.configure_template("   ")

    def test_build_single_requires_job_id(self):
        builder = JobMessageBuilder()
        with self.assertRaises(JobMessageError):
            builder.build_single(JobInfo(job_id=""))
        with self.assertRaises(JobMessageError):
            builder.build_single(None)

    def test_build_for_task_empty_rejected(self):
        builder = JobMessageBuilder()
        out = builder.build_for_task([])
        self.assertFalse(out["ok"])
        self.assertTrue(out["errors"])

    def test_job_id_placeholder_supported(self):
        builder = JobMessageBuilder(repo=self.repo)
        builder.configure_template("职位ID：{job_id} 链接：{url}")
        self.state.jobs["2286"] = make_job("2286")
        out = self.job_service().build_task_message({"job_ids": ["2286"]})
        self.assertIn("职位ID：2286", out["message"])


if __name__ == "__main__":
    unittest.main()