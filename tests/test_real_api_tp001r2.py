"""TP-API-001-R2（0.1.8-R2）专项测试：真实业务链路 + 双平台隔离 + 安全存储。

真实性边界（必须遵守）：
- 本文件全部使用**本地桩 HTTP 服务**（127.0.0.1 随机端口）：
  * hnwb 桩复用 R1 脚手架（tests/test_real_api_tp001r1.py）；
  * sxjob 桩严格按第一阶段真实取证形态构造（code=200、data.list/total/
    limit/offset/order、salary_low/high 字符串小数、job_detail_url 真实短链、
    created_at 带 Z、无权 HTTP 422＋code=90006）。
  **桩测试不是真实平台验证**；sxjob 真实只读取证见
  docs/evidence_TP-API-001-R2/，hnwb 真实验证仍待 Key（明确标记未完成）。
- 全部任务/群/职位/Key 为虚构演示数据；sxjob 测试 Key 为虚构
  "tp-r2-sxjob-demo-key-001"，绝不使用真实凭据。
- 桩服务只实现 GET（只读）；任何非 GET 请求一律 405。
- 运行环境要求：NO_PROXY="127.0.0.1,localhost"（防系统代理截获环回）。

覆盖任务书 §八 1~13（列表无 message/逐条详情/messages 真实样例/详情超时
404 鉴权/单条失败不垮批/type 区分/多群解析/群映射三态/数字状态 1~7/
push_start_at/职位 ID 与多职位/职位失败与字段缺失/递归脱敏）＋用户双平台
8 条要求（独立配置/独立连接/平台来源/跨平台不判重/分别适配/单节点规则/
群映射隔离/故障隔离）＋DPAPI fail closed。
§八 14~16（模拟 HTTP 回归/单节点 wxid 回归/发送安全回归）由既有套件
（test_mock_platform_api / test_api_sync / test_gui / test_ui_integration_tp002
/ test_real_api_tp001r1 等）覆盖，全量回归另行重跑留日志，不在本文件重复。
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from taskpilot.adapters.real_api_adapter import (
    HnwbReadonlyClient, RealApiAdapter, map_real_status, parse_to_wxids)
from taskpilot.adapters.sxjob_api_adapter import (
    SxjobApiAdapter, SxjobReadonlyClient, SXJOB_PENDING_REASON,
    map_sxjob_job, strip_personal_fields)
from taskpilot.database import Database
from taskpilot.repository import TaskRepository
from taskpilot.services.api_config_service import (
    ApiConfigService, MODE_MOCK, MODE_REAL,
    PLATFORM_HNWB, PLATFORM_SXJOB, PLATFORM_LABELS,
    STATE_REAL_CONFIGURED, STATE_CONNECTED_VERIFIED, STATE_MOCK_ONLY)
from taskpilot.services.group_mapping_service import GroupMappingService
from taskpilot.services.job_models import MISSING_FIELD_TEXT, JobMessageBuilder
from taskpilot.services.node_service import NodeService
from taskpilot.services.security_store import (
    SecretStoreError, protect_secret, unprotect_secret)
from taskpilot.services.sync_service import (
    SyncService, SyncError, SyncErrorKind, MockTaskAdapter, redact_sensitive)
from taskpilot.workers import SyncWorker

# 复用 R1 脚手架（tests/ 为命名空间包，无 __init__.py；兼容两种运行方式）
try:
    from tests.test_real_api_tp001r1 import (
        RealApiStubBase, make_task_record, make_detail, make_job,
        DEMO_NODE, TEST_KEY, FUTURE, _StubState, _StubHandler)
except ImportError:  # pragma: no cover - 直接以 tests 目录为 cwd 运行时
    from test_real_api_tp001r1 import (
        RealApiStubBase, make_task_record, make_detail, make_job,
        DEMO_NODE, TEST_KEY, FUTURE, _StubState, _StubHandler)

TEST_KEY_SX = "tp-r2-sxjob-demo-key-001"   # 虚构 sxjob 测试 Key，非真实凭据


def make_sxjob_job(job_id, **overrides):
    """sxjob 职位原始记录（虚构；字段形态按第一阶段真实取证）。

    salary_low/high 为字符串小数；job_detail_url 为平台真实短链形态；
    created_at/updated_at 带 UTC Z；contact_name/contact_mobile/ip 为
    个人敏感字段（适配器必须剔除）。
    """
    data = {"id": job_id, "title": f"演示职位{job_id}",
            "company_name": "演示公司（虚构）",
            "salary_display": "6000-8000元/月",
            "salary_low": "6000.00", "salary_high": "8000.00",
            "address": "合肥市高新区（虚构）",
            "content": f"演示职位描述{job_id}：负责示例工作（虚构内容）",
            "job_detail_url": f"https://www.sxjob.net/s/demo{job_id}",
            "is_validated": 1, "expired_status_code": 1,
            "created_at": "2026-12-01T02:00:00Z",
            "updated_at": "2026-12-01T02:00:00Z",
            "contact_name": "演示联系人（虚构）",
            "contact_mobile": "13800000000", "ip": "10.0.0.1"}
    data.update(overrides)
    return data


# ---------------------------------------------------------------- sxjob 本地桩

class _SxStubState:
    def __init__(self):
        self.jobs = []          # 职位列表原始记录
        self.fault = None       # (类型, 剩余次数, hang秒)
        self.requests = []      # (method, path, query字典, 是否带Key头)
        self.lock = threading.Lock()

    def arm(self, kind, times=1, hang=None):
        with self.lock:
            self.fault = [kind, times, hang]


class _SxStubHandler(BaseHTTPRequestHandler):
    server_version = "SxjobStub/1.0"

    def log_message(self, *args):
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
        has_key = self.headers.get("X-Api-Key") == TEST_KEY_SX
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
            if kind == "422_90006":
                return self._send(422, {"code": 90006, "message": "该密钥无权访问此接口"})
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
            if kind == "nolist":
                return self._send(200, {"code": 200,
                                        "data": {"limit": 20, "offset": 0, "total": 0}})
        if not has_key:
            # 已实测真实形态：无权/错误 Key → HTTP 422＋code=90006
            return self._send(422, {"code": 90006, "message": "该密钥无权访问此接口"})
        if parsed.path == "/job/list":
            limit = int(query.get("limit", 20))
            offset = int(query.get("offset", 0))
            page = state.jobs[offset:offset + limit]
            return self._send(200, {"code": 200,
                                    "data": {"limit": limit, "offset": offset,
                                             "order": ["-id"],
                                             "total": len(state.jobs), "list": page}})
        return self._send(404, {"code": 404, "message": "未知路径（桩）"})

    def _reject_write(self):
        state = self.server.stub_state
        with state.lock:
            state.requests.append((self.command, urllib.parse.urlparse(self.path).path,
                                   {}, self.headers.get("X-Api-Key") == TEST_KEY_SX))
        self._send(405, {"code": 405, "message": "本阶段只读：写入方法被拒绝（桩）"})

    do_POST = _reject_write
    do_PUT = _reject_write
    do_DELETE = _reject_write
    do_PATCH = _reject_write


class SxjobStubBase(unittest.TestCase):
    """每用例独立 sxjob 桩（随机端口）＋独立临时库＋已配置演示节点。"""

    def setUp(self):
        os.environ["NO_PROXY"] = "127.0.0.1,localhost"
        os.environ["no_proxy"] = "127.0.0.1,localhost"
        self.state = _SxStubState()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _SxStubHandler)
        self.httpd.stub_state = self.state
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        # R3 豁免调整（TP-API-001-R3 §5，见 docs/测试豁免记录_TP-API-001-R3.md）：
        # 客户端新增 429/5xx/超时退避重试（生产默认 max_retries=3）；本基类
        # 客户端显式 max_retries=0，保留既有"单次故障→错误分类"断言语义。
        # 重试/退避行为专项测试见 tests/test_tp001r3.py。
        self.client = SxjobReadonlyClient(self.base, TEST_KEY_SX, timeout=5, max_retries=0)
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "tp_sx.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(DEMO_NODE)
        self.api_config_sx = ApiConfigService(self.repo, PLATFORM_SXJOB)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    def make_adapter(self, page_limit=20):
        return SxjobApiAdapter(self.base, TEST_KEY_SX, timeout=5, page_limit=page_limit,
                               repo=self.repo, node_service=self.node)

    def make_sync(self, adapter=None):
        return SyncService(self.repo, adapter=adapter or self.make_adapter(),
                           node_service=self.node, api_config=self.api_config_sx)


# ---------------------------------------------------------------- sxjob 客户端

class SxjobClientTests(SxjobStubBase):
    def test_api_key_in_header_not_url(self):
        self.state.jobs = [make_sxjob_job(9001)]
        self.client.job_list(limit=5, offset=0)
        method, path, query, has_key = self.state.requests[-1]
        self.assertEqual(method, "GET")
        self.assertEqual(path, "/job/list")
        self.assertTrue(has_key)
        self.assertNotIn(TEST_KEY_SX, json.dumps(query))
        self.assertNotIn("api_key", query)
        self.assertNotIn("key", query)

    def test_empty_key_refuses_without_request(self):
        client = SxjobReadonlyClient(self.base, "", timeout=5)
        with self.assertRaises(SyncError) as ctx:
            client.job_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertIn("sxjob 平台 API Key 未配置", str(ctx.exception))
        self.assertEqual(self.state.requests, [])

    def test_wrong_key_422_90006_auth(self):
        client = SxjobReadonlyClient(self.base, "wrong-key", timeout=5)
        with self.assertRaises(SyncError) as ctx:
            client.job_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.AUTH)
        self.assertIn("90006", str(ctx.exception))
        self.assertNotIn(TEST_KEY_SX, str(ctx.exception))

    def _expect(self, fault, kind, fragment=None):
        self.state.arm(fault)
        with self.assertRaises(SyncError) as ctx:
            self.client.job_list()
        self.assertEqual(ctx.exception.kind, kind)
        if fragment:
            self.assertIn(fragment, str(ctx.exception))

    def test_http_422_code_90006_auth(self):
        self.state.arm("422_90006")
        with self.assertRaises(SyncError) as ctx:
            self.client.job_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.AUTH)
        text = str(ctx.exception)
        self.assertIn("平台鉴权失败（HTTP 422，code=90006）", text)
        self.assertIn("该密钥无权访问此接口", text)

    def test_http_401_auth(self):
        self._expect("401", SyncErrorKind.AUTH, "HTTP 401")

    def test_http_403_auth(self):
        self._expect("403", SyncErrorKind.AUTH, "HTTP 403")

    def test_business_90002_auth(self):
        self._expect("90002", SyncErrorKind.AUTH, "平台鉴权失败（code=90002）")

    def test_http_429_rate_limit(self):
        self._expect("429", SyncErrorKind.SERVER, "HTTP 429：平台限流")

    def test_http_500_server(self):
        self._expect("500", SyncErrorKind.SERVER, "HTTP 500")

    def test_unknown_business_code_server(self):
        self._expect("biz", SyncErrorKind.SERVER, "平台业务错误（code=77777）")

    def test_bad_json_format(self):
        self._expect("badjson", SyncErrorKind.FORMAT, "非法 JSON")

    def test_non_object_payload_format(self):
        self._expect("notdict", SyncErrorKind.FORMAT, "不是 JSON 对象")

    def test_timeout_network(self):
        self.state.arm("500", times=1, hang=1.5)
        client = SxjobReadonlyClient(self.base, TEST_KEY_SX, timeout=0.3, max_retries=0)  # R3 豁免：单次超时分类
        with self.assertRaises(SyncError) as ctx:
            client.job_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.NETWORK)
        self.assertIn("网络超时", str(ctx.exception))

    def test_unreachable_network(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        with self.assertRaises(SyncError) as ctx:
            self.client.job_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.NETWORK)
        self.assertIn("网络错误", str(ctx.exception))

    def test_error_message_no_key_leak(self):
        self.state.arm("500")
        with self.assertRaises(SyncError) as ctx:
            self.client.job_list()
        self.assertNotIn(TEST_KEY_SX, str(ctx.exception))

    def test_health_check_ok(self):
        self.state.jobs = [make_sxjob_job(9001)]
        out = self.client.health_check()
        self.assertTrue(out["ok"])
        self.assertFalse(out["simulated"])
        self.assertIn("sxjob 平台只读接口可达", out["message"])

    def test_health_check_auth_failure(self):
        self.state.arm("422_90006")
        out = self.client.health_check()
        self.assertFalse(out["ok"])
        self.assertIn("鉴权失败", out["message"])

    def test_readonly_get_only(self):
        self.state.jobs = [make_sxjob_job(9001)]
        self.client.job_list()
        self.client.health_check()
        self.assertTrue(all(m == "GET" for m, _, _, _ in self.state.requests))


# ---------------------------------------------------------------- sxjob 列表映射

class SxjobListMappingTests(SxjobStubBase):
    def test_total_driven_pagination(self):
        self.state.jobs = [make_sxjob_job(9000 + i) for i in range(5)]
        records = self.make_adapter(page_limit=2).fetch_tasks()
        self.assertEqual(len(records), 5)
        calls = [r for r in self.state.requests if r[1] == "/job/list"]
        self.assertEqual([q["offset"] for _, _, q, _ in calls], ["0", "2", "4"])
        self.assertTrue(all(q["limit"] == "2" for _, _, q, _ in calls))

    def test_empty_list(self):
        self.assertEqual(self.make_adapter().fetch_tasks(), [])

    def test_data_list_missing_format(self):
        self.state.arm("nolist")
        with self.assertRaises(SyncError) as ctx:
            self.make_adapter().fetch_tasks()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertIn("data.list 缺失", str(ctx.exception))

    def test_non_dict_item_not_drop_batch(self):
        self.state.jobs = [make_sxjob_job(9001), "坏记录"]
        records = self.make_adapter().fetch_tasks()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[1], {})

    def test_field_mapping_and_passthrough(self):
        job = make_sxjob_job(9001)
        self.state.jobs = [job]
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertEqual(rec["platform"], "sxjob")
        self.assertEqual(rec["external_task_id"], "9001")
        self.assertEqual(rec["title"], job["title"])
        self.assertEqual(rec["wxid"], DEMO_NODE)
        self.assertEqual(rec["group_name"], "")
        self.assertEqual(rec["scheduled_at"], "")
        self.assertEqual(rec["status"], "pending")
        self.assertIn(SXJOB_PENDING_REASON, rec["force_paused_reason"])
        self.assertEqual(rec["company_name"], job["company_name"])
        self.assertEqual(rec["salary_display"], job["salary_display"])
        self.assertEqual(rec["salary_low"], "6000.00")   # 字符串小数原样保留
        self.assertEqual(rec["salary_high"], "8000.00")
        self.assertEqual(rec["job_detail_url"], job["job_detail_url"])
        self.assertEqual(rec["is_validated"], 1)
        self.assertEqual(rec["expired_status_code"], 1)
        self.assertIsNone(rec["push_start_at"])
        self.assertEqual(rec["to_wxids_list"], [])
        self.assertEqual(rec["job_ids"], ["9001"])
        self.assertEqual(rec["detail_urls"], {"9001": job["job_detail_url"]})
        jd = rec["jobs"][0]
        self.assertEqual(set(jd), {"job_id", "name", "salary", "location",
                                   "description", "requirements", "simulated",
                                   "source_detail"})   # to_dict 无 raw 键
        self.assertFalse(jd["simulated"])
        self.assertEqual(jd["name"], job["title"])
        self.assertEqual(jd["salary"], job["salary_display"])
        self.assertEqual(jd["location"], job["address"])
        self.assertEqual(jd["description"], job["content"])
        self.assertEqual(jd["requirements"], "")

    def test_personal_sensitive_stripped(self):
        self.state.jobs = [make_sxjob_job(9001)]
        rec = self.make_adapter().fetch_tasks()[0]
        raw_text = json.dumps(rec["raw"], ensure_ascii=False)
        for key in ("contact_name", "contact_mobile", "ip"):
            self.assertNotIn(key, rec["raw"])
        self.assertNotIn("13800000000", raw_text)
        self.assertNotIn("演示联系人", raw_text)
        self.assertNotIn("10.0.0.1", raw_text)

    def test_nested_credentials_redacted(self):
        job = make_sxjob_job(9001, extra={"api_key": "LEAK", "token": "LEAK-T",
                                          "arr": [{"password": "LEAK-P"}]})
        self.state.jobs = [job]
        rec = self.make_adapter().fetch_tasks()[0]
        text = json.dumps(rec["raw"], ensure_ascii=False)
        self.assertNotIn("LEAK", text)
        self.assertNotIn("api_key", text)
        self.assertNotIn("password", text)

    def test_missing_short_link_explicit_error_message_still_built(self):
        self.state.jobs = [make_sxjob_job(9001, job_detail_url="")]
        rec = self.make_adapter().fetch_tasks()[0]
        errs = "；".join(rec["job_errors"])
        self.assertIn("缺少平台详情短链 job_detail_url", errs)
        self.assertIn("不凭空拼接链接", errs)
        self.assertEqual(rec["detail_urls"], {})
        # 消息仍生成，缺失链接明确标注（不虚构 URL）
        self.assertIn(MISSING_FIELD_TEXT, rec["message"])
        self.assertIn("演示职位9001", rec["message"])

    def test_missing_id_explicit_error(self):
        self.state.jobs = [make_sxjob_job(9001, id="")]
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertEqual(rec["external_task_id"], "")
        self.assertTrue(any("职位 ID 缺失" in e for e in rec["job_errors"]))
        self.assertNotIn("job_ids", rec)

    def test_incremental_not_claimed(self):
        adapter = self.make_adapter()
        self.assertFalse(adapter.supports_incremental)
        self.state.jobs = [make_sxjob_job(9001)]
        adapter.fetch_tasks()
        self.assertIsNone(adapter.last_max_updated_at)

    def test_message_contains_real_short_link(self):
        job = make_sxjob_job(9001)
        self.state.jobs = [job]
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertIn(job["job_detail_url"], rec["message"])
        self.assertIn(job["title"], rec["message"])
        self.assertIn(job["salary_display"], rec["message"])

    def test_wxid_local_node_attribution(self):
        self.state.jobs = [make_sxjob_job(9001)]
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertEqual(rec["wxid"], DEMO_NODE)

    def test_wxid_none_when_node_unconfigured(self):
        self.state.jobs = [make_sxjob_job(9001)]
        # 无节点服务 → None
        ad = SxjobApiAdapter(self.base, TEST_KEY_SX, timeout=5,
                             repo=self.repo, node_service=None)
        self.assertIsNone(ad.fetch_tasks()[0]["wxid"])
        # 未配置节点的全新库 → None（由引擎单节点规则拒绝）
        tmp2 = tempfile.TemporaryDirectory()
        try:
            db2 = Database(Path(tmp2.name) / "n.db")
            repo2 = TaskRepository(db2)
            node2 = NodeService(db2)
            ad2 = SxjobApiAdapter(self.base, TEST_KEY_SX, timeout=5,
                                  repo=repo2, node_service=node2)
            self.assertIsNone(ad2.fetch_tasks()[0]["wxid"])
        finally:
            tmp2.cleanup()

    def test_map_sxjob_job_standard_object(self):
        job = map_sxjob_job(make_sxjob_job(9001))
        self.assertFalse(job.simulated)
        self.assertIn("sxjob.net GET /openapi/job/list", job.source_detail)
        self.assertEqual(job.job_id, "9001")
        self.assertNotIn("contact_mobile", job.raw)

    def test_strip_personal_fields_returns_new_structure(self):
        raw = make_sxjob_job(9001)
        cleaned = strip_personal_fields(raw)
        self.assertIn("contact_mobile", raw)      # 入参不被修改
        self.assertNotIn("contact_mobile", cleaned)


# ---------------------------------------------------------------- sxjob 同步引擎

class SxjobSyncEngineTests(SxjobStubBase):
    def test_sync_inserts_paused_pending_manual_config(self):
        self.state.jobs = [make_sxjob_job(9001)]
        result = self.make_sync().sync_now()
        self.assertEqual(result["inserted"], 1)
        self.assertEqual(result["inserted_paused"], 1)
        self.assertFalse(result["simulated"])
        row = self.repo.find_external("sxjob:9001")
        self.assertIsNotNone(row)
        self.assertEqual(row["status"], "paused")
        self.assertEqual(row["group_name"], "")
        self.assertIn("待人工配置目标群映射与发送时间", row.get("sync_error") or "")

    def test_duplicate_dedup_within_platform(self):
        self.state.jobs = [make_sxjob_job(9001)]
        sync = self.make_sync()
        first = sync.sync_now()
        second = sync.sync_now()
        self.assertEqual(first["inserted"], 1)
        self.assertEqual(second["inserted"], 0)
        self.assertEqual(second["skipped_duplicate"], 1)

    def test_node_unconfigured_rejected(self):
        self.state.jobs = [make_sxjob_job(9001)]
        tmp2 = tempfile.TemporaryDirectory()
        try:
            db2 = Database(Path(tmp2.name) / "n.db")
            repo2 = TaskRepository(db2)
            node2 = NodeService(db2)   # 未 configure
            ad = SxjobApiAdapter(self.base, TEST_KEY_SX, timeout=5,
                                 repo=repo2, node_service=node2)
            sync = SyncService(repo2, adapter=ad, node_service=node2,
                               api_config=ApiConfigService(repo2, PLATFORM_SXJOB))
            result = sync.sync_now()
            self.assertEqual(result["inserted"], 0)
            self.assertEqual(result["errors"][0]["kind"], "node")
        finally:
            tmp2.cleanup()

    def test_simulated_flag_false(self):
        adapter = self.make_adapter()
        self.assertFalse(adapter.simulated)
        self.assertEqual(adapter.name, "sxjob")
        self.state.jobs = [make_sxjob_job(9001)]
        self.assertFalse(self.make_sync(adapter).sync_now()["simulated"])

    def test_raw_snapshot_no_sensitive(self):
        self.state.jobs = [make_sxjob_job(9001, token="LEAK-T",
                                          nested={"api_key": "LEAK"})]
        self.make_sync().sync_now()
        meta = self.repo.get_external_meta("sxjob:9001")
        self.assertIsNotNone(meta)
        self.assertNotIn("LEAK", meta["raw_json"])
        self.assertNotIn("contact_mobile", meta["raw_json"])
        self.assertNotIn("13800000000", meta["raw_json"])
        self.assertIn("已移除凭据类字段", meta["redact_note"])

    def test_record_sync_result_lands_sxjob_key(self):
        self.state.jobs = [make_sxjob_job(9001)]
        self.make_sync().sync_now()
        cfg = self.api_config_sx.get_config()
        lsr = cfg["last_sync_result"]
        self.assertEqual(lsr["inserted_paused"], 1)
        self.assertFalse(lsr["simulated"])
        self.assertIn("skipped_detail_error", lsr)
        self.assertIn("skipped_unsupported_type", lsr)
        self.assertIsNotNone(cfg["last_sync_at"])
        # hnwb 配置键不受影响（独立存储）：迁移预置默认值，last_sync_at 仍为空
        h_cfg = ApiConfigService(self.repo, PLATFORM_HNWB).get_config()
        self.assertIsNone(h_cfg["last_sync_at"])


# ---------------------------------------------------------------- hnwb 业务链路

class HnwbChainTests(RealApiStubBase):
    def test_list_no_message_and_per_task_detail_requested(self):
        ids = ["R2-CHAIN-1", "R2-CHAIN-2"]
        self.state.tasks = [make_task_record(i) for i in ids]
        self.seed_task_details(ids)
        records = self.make_adapter().fetch_tasks()
        self.assertEqual(len(records), 2)
        for raw in self.state.tasks:
            self.assertNotIn("message", raw)   # 列表桩绝不臆造 message
        detail_calls = [r for r in self.state.requests if r[1] == "/wxb-task/detail"]
        self.assertEqual(sorted(q["id"] for _, _, q, _ in detail_calls), sorted(ids))
        for rec in records:
            self.assertIn("演示职位2286", rec["message"])   # 消息来自详情职位链路

    def test_messages_real_sample_job_card(self):
        ext = "R2-MSG-1"
        self.state.tasks = [make_task_record(ext)]
        self.state.details[ext] = make_detail(
            ext, messages=json.dumps({"type": "job_card", "content": {"job_id": 2286}},
                                     ensure_ascii=False))
        self.state.jobs["2286"] = make_job("2286")
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertEqual(rec["job_ids"], ["2286"])
        self.assertIn("演示职位2286", rec["message"])

    def test_single_detail_failure_not_crash_batch(self):
        self.state.tasks = [make_task_record("R2-OK"), make_task_record("R2-BAD")]
        self.seed_task_details(["R2-OK"])   # R2-BAD 无详情 → 桩 40401
        records = self.make_adapter().fetch_tasks()
        self.assertEqual(len(records), 2)
        bad = next(r for r in records if r["external_task_id"] == "R2-BAD")
        self.assertEqual(bad["detail_error"]["kind"], "server")
        self.assertIn("40401", bad["detail_error"]["reason"])
        ok = next(r for r in records if r["external_task_id"] == "R2-OK")
        self.assertIn("演示职位2286", ok["message"])
        result = self.make_sync().sync_now()
        self.assertEqual(result["inserted"], 1)
        self.assertEqual(result["skipped_detail_error"], 1)
        err = next(e for e in result["errors"] if e["kind"] == "detail_error")
        self.assertIn("R2-BAD", err["reason"])
        self.assertIn("详情获取失败", err["reason"])

    def test_detail_timeout_network(self):
        self.state.tasks = [make_task_record("R2-TMO")]
        self.seed_task_details(["R2-TMO"])
        adapter = self.make_adapter()
        with patch.object(adapter.client, "task_detail",
                          side_effect=SyncError(SyncErrorKind.NETWORK, "网络超时（测试注入）")):
            rec = adapter.fetch_tasks()[0]
            self.assertEqual(rec["detail_error"]["kind"], "network")
            result = self.make_sync(adapter).sync_now()
        self.assertEqual(result["skipped_detail_error"], 1)

    def test_detail_auth_failure(self):
        self.state.tasks = [make_task_record("R2-AUTH")]
        self.seed_task_details(["R2-AUTH"])
        adapter = self.make_adapter()
        with patch.object(adapter.client, "task_detail",
                          side_effect=SyncError(SyncErrorKind.AUTH, "鉴权失败（测试注入）")):
            rec = adapter.fetch_tasks()[0]
        self.assertEqual(rec["detail_error"]["kind"], "auth")

    def test_map_real_status_table(self):
        # R3 豁免调整（TP-API-001-R3 §4，见 docs/测试豁免记录_TP-API-001-R3.md）：
        # 用户 OpenAPI 权威语义已确认——1创建中 2等待中 3推送中 4已完成
        # 5已取消 6已超时 7重推中；原"1/2/4~7 全部 paused＋语义待验证"断言废止。
        expected = {1: "paused", 2: "pending", 3: "sending", 4: "completed",
                    5: "cancelled", 6: "stopped", 7: "sending"}
        for num, mapped in expected.items():
            got, reason = map_real_status(num)
            self.assertEqual(got, mapped)
            self.assertEqual(map_real_status(str(num)), (got, reason))
        self.assertIn("创建中", map_real_status(1)[1])
        self.assertIn("状态待核验", map_real_status(1)[1])
        self.assertEqual(map_real_status(2)[1], "")   # 等待中=可调度语义，无暂停原因
        self.assertIn("推送中", map_real_status(3)[1])
        self.assertIn("重推中", map_real_status(7)[1])
        for num in (3, 7):
            self.assertIn("不得当作等待任务再次发送", map_real_status(num)[1])
        for num in (4, 5, 6):   # 终态语义已确认，无需暂停原因
            self.assertEqual(map_real_status(num)[1], "")
        mapped, reason = map_real_status(99)
        self.assertEqual(mapped, "paused")
        self.assertIn("未知平台数字状态 99", reason)
        self.assertIn("状态待核验", reason)
        mapped, reason = map_real_status("")
        self.assertEqual(mapped, "paused")
        self.assertIn("平台任务状态为空", reason)
        mapped, reason = map_real_status(None)
        self.assertEqual(mapped, "paused")
        self.assertIn("平台任务状态为空", reason)
        self.assertEqual(map_real_status("completed"), ("completed", ""))

    def test_numeric_status_1_2_4_7_engine_paused(self):
        # R3 豁免调整（TP-API-001-R3 §4，见 docs/测试豁免记录_TP-API-001-R3.md）：
        # 本例多群未映射 → force_paused 仍生效：1创建中→paused（状态待核验）、
        # 2等待中→pending 被多群未映射强制 paused、4/5/6 终态不被覆盖、
        # 7重推中→sending 本地 paused。原"全部 paused＋语义待验证"断言废止。
        nums = [1, 2, 4, 5, 6, 7]
        ids = [f"R2-ST-{n}" for n in nums]
        self.state.tasks = [make_task_record(i, status=n) for i, n in zip(ids, nums)]
        self.seed_task_details(ids)
        self.make_sync().sync_now()
        expected = {1: ("paused", "paused"), 2: ("paused", "pending"),
                    4: ("completed", "completed"), 5: ("cancelled", "cancelled"),
                    6: ("stopped", "stopped"), 7: ("paused", "sending")}
        for i, n in zip(ids, nums):
            row = self.repo.find_external(i)
            local, external = expected[n]
            self.assertEqual(row["status"], local)
            self.assertEqual(row["external_status"], external)
        self.assertIn("状态待核验",
                      self.repo.find_external("R2-ST-1").get("sync_error") or "")
        self.assertIn("多群任务",
                      self.repo.find_external("R2-ST-2").get("sync_error") or "")

    def test_status_3_engine_paused_not_resend(self):
        self.state.tasks = [make_task_record("R2-ST-3", status=3)]
        self.seed_task_details(["R2-ST-3"])
        self.make_sync().sync_now()
        row = self.repo.find_external("R2-ST-3")
        self.assertEqual(row["status"], "paused")
        self.assertEqual(row["external_status"], "sending")
        self.assertIn("推送中", row.get("sync_error") or "")

    def test_status_string_3_same_as_int(self):
        self.state.tasks = [make_task_record("R2-ST-S3", status="3")]
        self.seed_task_details(["R2-ST-S3"])
        self.make_sync().sync_now()
        row = self.repo.find_external("R2-ST-S3")
        self.assertEqual(row["status"], "paused")
        self.assertEqual(row["external_status"], "sending")

    def test_unknown_numeric_status_paused(self):
        self.state.tasks = [make_task_record("R2-ST-99", status=99)]
        self.seed_task_details(["R2-ST-99"])
        self.make_sync().sync_now()
        row = self.repo.find_external("R2-ST-99")
        self.assertEqual(row["status"], "paused")
        self.assertIn("未知平台数字状态 99", row.get("sync_error") or "")

    def test_empty_status_paused(self):
        self.state.tasks = [make_task_record("R2-ST-E", status="")]
        self.seed_task_details(["R2-ST-E"])
        self.make_sync().sync_now()
        row = self.repo.find_external("R2-ST-E")
        self.assertEqual(row["status"], "paused")
        self.assertIn("平台任务状态为空", row.get("sync_error") or "")

    def test_terminal_status_not_overridden_by_force_paused(self):
        # 双群未映射会产生 force_paused_reason，但 completed 终态不被覆盖
        self.state.tasks = [make_task_record("R2-ST-C", status="completed")]
        self.seed_task_details(["R2-ST-C"])
        self.make_sync().sync_now()
        row = self.repo.find_external("R2-ST-C")
        self.assertEqual(row["status"], "completed")

    def test_push_start_at_timezone_and_delayed_time_not_scheduled(self):
        push = "2099-01-01T09:00:00+08:00"
        expected = datetime.fromisoformat(push).astimezone().strftime("%Y-%m-%dT%H:%M:%S")
        self.state.tasks = [make_task_record("R2-TZ", push_start_at=push, delayed_time=7200)]
        self.seed_task_details(["R2-TZ"])
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertEqual(rec["scheduled_at"], expected)
        self.assertEqual(rec["push_start_at"], push)
        self.assertEqual(rec["delayed_time"], 7200)   # 仅透传，不纳入调度计算

    def test_type2_customer_task_unsupported_no_detail(self):
        self.state.tasks = [make_task_record("R2-T2", type=2)]
        records = self.make_adapter().fetch_tasks()
        rec = records[0]
        self.assertEqual(rec["unsupported"], "customer_task")
        self.assertNotIn("group_resolutions", rec)
        detail_calls = [r for r in self.state.requests if r[1] == "/wxb-task/detail"]
        self.assertEqual(detail_calls, [])   # 客户任务不请求详情
        result = self.make_sync().sync_now()
        self.assertEqual(result["inserted"], 0)
        self.assertEqual(result["skipped_unsupported_type"], 1)
        err = result["errors"][0]
        self.assertEqual(err["kind"], "unsupported_type")
        self.assertIn("客户任务（type=2）", err["reason"])

    def test_type1_single_mapped_group_pending(self):
        GroupMappingService(self.repo).set_mapping("wrR1ChatA", "本机企微演示群A（虚构）")
        self.state.tasks = [make_task_record("R2-T1", to_wxids=["wrR1ChatA"])]
        self.seed_task_details(["R2-T1"])
        result = self.make_sync().sync_now()
        self.assertEqual(result["inserted"], 1)
        self.assertEqual(result["inserted_paused"], 0)
        row = self.repo.find_external("R2-T1")
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["group_name"], "本机企微演示群A（虚构）")

    def test_multi_group_all_mapped_still_paused(self):
        gm = GroupMappingService(self.repo)
        gm.set_mapping("wrR1ChatA", "群A")
        gm.set_mapping("wrR1ChatB", "群B")
        self.state.tasks = [make_task_record("R2-MG")]   # 默认双群
        self.seed_task_details(["R2-MG"])
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertEqual(rec["group_name"], "")
        reason = rec["force_paused_reason"]
        self.assertIn("多群任务（2 个目标群）", reason)
        self.assertIn("wrR1ChatA", reason)
        self.assertIn("wrR1ChatB", reason)
        self.assertEqual([r["state"] for r in rec["group_resolutions"]], ["mapped", "mapped"])
        self.make_sync().sync_now()
        self.assertEqual(self.repo.find_external("R2-MG")["status"], "paused")

    def test_single_group_unmapped_paused(self):
        self.state.tasks = [make_task_record("R2-UM", to_wxids=["wrR1ChatA"])]
        self.seed_task_details(["R2-UM"])
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertIn("外部群 wrR1ChatA 未映射", rec["force_paused_reason"])
        self.assertEqual(rec["group_name"], "")
        self.make_sync().sync_now()
        self.assertEqual(self.repo.find_external("R2-UM")["status"], "paused")

    def test_empty_to_wxids_paused(self):
        self.state.tasks = [make_task_record("R2-EG", to_wxids=[])]
        self.seed_task_details(["R2-EG"])
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertIn("任务未指定目标群（to_wxids 为空）", rec["force_paused_reason"])
        result = self.make_sync().sync_now()
        self.assertEqual(result["inserted_paused"], 1)

    def test_unknown_task_type_paused(self):
        self.state.tasks = [make_task_record("R2-T9", type=9)]
        self.seed_task_details(["R2-T9"])
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertIn("未知任务类型", rec["force_paused_reason"])

    def test_job_api_failure_force_paused(self):
        self.state.tasks = [make_task_record("R2-JF")]
        self.state.details["R2-JF"] = make_detail("R2-JF", job_ids=["9999"])  # 职位不存在
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertIn("职位消息生成失败", rec["force_paused_reason"])
        self.assertEqual(rec["message"], "")
        self.make_sync().sync_now()
        self.assertEqual(self.repo.find_external("R2-JF")["status"], "paused")

    def test_job_missing_fields_marked(self):
        self.state.tasks = [make_task_record("R2-JM")]
        self.state.details["R2-JM"] = make_detail("R2-JM", job_ids=["2286"])
        self.state.jobs["2286"] = make_job("2286", salary="", location="")
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertIn(MISSING_FIELD_TEXT, rec["message"])

    def test_multi_job_message_all_present(self):
        self.state.tasks = [make_task_record("R2-MJ")]
        self.seed_task_details(["R2-MJ"], job_ids=("2286", "2287"))
        rec = self.make_adapter().fetch_tasks()[0]
        self.assertIn("演示职位2286", rec["message"])
        self.assertIn("演示职位2287", rec["message"])
        self.assertIn(JobMessageBuilder.MULTI_JOB_SEPARATOR.strip(), rec["message"])
        self.assertEqual(rec["job_ids"], ["2286", "2287"])

    def test_raw_nested_credentials_redacted_in_snapshot(self):
        self.state.tasks = [make_task_record("R2-RED", extra={
            "api_key": "LEAK", "list": [{"token": "LEAK-T"}]})]
        self.seed_task_details(["R2-RED"])
        self.make_sync().sync_now()
        meta = self.repo.get_external_meta("R2-RED")
        self.assertNotIn("LEAK", meta["raw_json"])
        self.assertNotIn("api_key", meta["raw_json"])
        self.assertNotIn("token", meta["raw_json"])

    def test_parse_to_wxids_comma_dedup(self):
        self.assertEqual(parse_to_wxids("wrR1ChatA, wrR1ChatB ,wrR1ChatA"),
                         ["wrR1ChatA", "wrR1ChatB"])
        self.assertEqual(parse_to_wxids(None), [])
        self.assertEqual(parse_to_wxids(["a", " a ", "b", "a"]), ["a", "b"])


# ---------------------------------------------------------------- 递归脱敏

class RedactionTests(unittest.TestCase):
    def test_nested_dict(self):
        src = {"a": {"api_key": "X", "b": {"token": "Y"}}, "keep": 1}
        out = redact_sensitive(src)
        self.assertEqual(out, {"a": {"b": {}}, "keep": 1})

    def test_list_of_dicts(self):
        src = {"items": [{"password": "P", "ok": 1}, {"secret": "S"}]}
        out = redact_sensitive(src)
        self.assertEqual(out, {"items": [{"ok": 1}, {}]})

    def test_tuple_recursed(self):
        src = {"t": ({"authorization": "A"}, {"keep": 2})}
        out = redact_sensitive(src)
        self.assertEqual(out, {"t": [{}, {"keep": 2}]})

    def test_case_insensitive(self):
        src = {"API_KEY": "X", "ApiKey": "Y", "TOKEN": "Z", "Secret": "S",
               "PASSWORD": "P", "Authorization": "A", "normal": 1}
        self.assertEqual(redact_sensitive(src), {"normal": 1})

    def test_input_not_mutated(self):
        src = {"api_key": "X", "nested": {"token": "Y"}}
        snapshot = json.dumps(src, sort_keys=True)
        redact_sensitive(src)
        self.assertEqual(json.dumps(src, sort_keys=True), snapshot)

    def test_scalar_passthrough(self):
        self.assertEqual(redact_sensitive("text"), "text")
        self.assertEqual(redact_sensitive(5), 5)
        self.assertIsNone(redact_sensitive(None))


# ---------------------------------------------------------------- 双平台隔离

class DualPlatformTests(SxjobStubBase):
    """用户 8 条双平台要求：独立配置/连接/去重/群映射/故障隔离。"""

    def setUp(self):
        super().setUp()
        self.h_state = _StubState()
        self.h_httpd = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
        self.h_httpd.stub_state = self.h_state
        self.h_thread = threading.Thread(target=self.h_httpd.serve_forever, daemon=True)
        self.h_thread.start()
        self.h_base = f"http://127.0.0.1:{self.h_httpd.server_address[1]}"
        self.h_client = HnwbReadonlyClient(self.h_base, TEST_KEY, timeout=5)
        self.api_config_h = ApiConfigService(self.repo, PLATFORM_HNWB)

    def tearDown(self):
        self.h_httpd.shutdown()
        self.h_httpd.server_close()
        self.h_thread.join(timeout=5)
        super().tearDown()

    def _hnwb_adapter(self):
        return RealApiAdapter(self.h_base, TEST_KEY, timeout=5,
                              repo=self.repo, detail_interval=0)

    def _hnwb_sync(self, adapter=None):
        return SyncService(self.repo, adapter=adapter or self._hnwb_adapter(),
                           node_service=self.node, api_config=self.api_config_h)

    def _seed_hnwb(self, ext_id):
        self.h_state.tasks = [make_task_record(ext_id)]
        self.h_state.details[ext_id] = make_detail(ext_id, job_ids=["2286"])
        self.h_state.jobs["2286"] = make_job("2286")

    def test_independent_config_storage_keys(self):
        self.api_config_sx.save_config(self.base, TEST_KEY_SX)
        self.api_config_h.save_config(self.h_base, TEST_KEY)
        self.assertIsNotNone(self.repo.get_setting("api_config_sxjob"))
        self.assertIsNotNone(self.repo.get_setting("api_config"))
        self.assertEqual(self.api_config_sx.get_config()["base_url"], self.base)
        self.assertEqual(self.api_config_h.get_config()["base_url"], self.h_base)

    def test_default_base_url_per_platform(self):
        self.assertEqual(self.api_config_sx.get_config()["base_url"],
                         "https://www.sxjob.net/openapi")
        self.assertEqual(self.api_config_h.get_config()["base_url"], "")

    def test_sxjob_connection_independent_of_hnwb(self):
        self.state.jobs = [make_sxjob_job(9001)]
        self.api_config_sx.save_config(self.base, TEST_KEY_SX)
        out = self.api_config_sx.test_real_connection()
        self.assertTrue(out["ok"])
        self.assertEqual(out["platform"], PLATFORM_SXJOB)
        self.assertEqual(self.api_config_sx.get_config()["connection_state"],
                         STATE_CONNECTED_VERIFIED)
        # hnwb 未配置 → 失败且不发请求，不受 sxjob 成功影响
        hout = self.api_config_h.test_real_connection()
        self.assertFalse(hout["ok"])
        self.assertEqual(hout["platform"], PLATFORM_HNWB)
        self.assertEqual(self.h_state.requests, [])

    def test_hnwb_connection_independent_of_sxjob(self):
        self._seed_hnwb("R2-CONN")
        self.api_config_h.save_config(self.h_base, TEST_KEY)
        self.api_config_h.set_api_mode(MODE_REAL)
        hout = self.api_config_h.test_real_connection()
        self.assertTrue(hout["ok"])
        # sxjob 未配置 Key → 失败不发请求
        sout = self.api_config_sx.test_real_connection()
        self.assertFalse(sout["ok"])
        self.assertIn(PLATFORM_LABELS[PLATFORM_SXJOB], sout["message"])
        self.assertEqual(self.state.requests, [])

    def test_same_id_cross_platform_not_duplicate(self):
        self._seed_hnwb("100")
        self.state.jobs = [make_sxjob_job(100)]
        h_sync = self._hnwb_sync()
        s_sync = self.make_sync()
        self.assertEqual(h_sync.sync_now()["inserted"], 1)
        self.assertEqual(s_sync.sync_now()["inserted"], 1)
        self.assertIsNotNone(self.repo.find_external("100"))
        self.assertIsNotNone(self.repo.find_external("sxjob:100"))
        # 各自平台内去重仍生效
        self.assertEqual(h_sync.sync_now()["skipped_duplicate"], 1)
        self.assertEqual(s_sync.sync_now()["skipped_duplicate"], 1)

    def test_platform_source_recorded(self):
        self._seed_hnwb("R2-SRC")
        self.state.jobs = [make_sxjob_job(9002)]
        self._hnwb_sync().sync_now()
        self.make_sync().sync_now()
        h_meta = self.repo.get_external_meta("R2-SRC")
        s_meta = self.repo.get_external_meta("sxjob:9002")
        self.assertIn('"platform": "hnwb"', h_meta["raw_json"])
        self.assertIn('"platform": "sxjob"', s_meta["raw_json"])

    def test_group_mapping_platform_isolation(self):
        gm_h = GroupMappingService(self.repo, PLATFORM_HNWB)
        gm_s = GroupMappingService(self.repo, PLATFORM_SXJOB)
        self.assertEqual(gm_h.storage_key, "external_group_mapping")
        self.assertEqual(gm_s.storage_key, "external_group_mapping_sxjob")
        gm_h.set_mapping("wrR1ChatA", "hnwb群A")
        self.assertEqual(gm_s.resolve_chat_id("wrR1ChatA"), (None, "unmapped"))
        gm_s.set_mapping("wrR1ChatA", "sxjob群A")
        self.assertEqual(gm_h.resolve_chat_id("wrR1ChatA"), ("hnwb群A", "mapped"))
        self.assertEqual(gm_s.resolve_chat_id("wrR1ChatA"), ("sxjob群A", "mapped"))

    def test_worker_hnwb_failure_not_affect_sxjob(self):
        self.state.jobs = [make_sxjob_job(9001)]
        main = SyncService(self.repo,
                           adapter=MockTaskAdapter(error=SyncError(SyncErrorKind.NETWORK, "hnwb故障（测试）")),
                           node_service=self.node, api_config=self.api_config_h)
        sx = self.make_sync()
        worker = SyncWorker(main, extra_services={PLATFORM_SXJOB: sx})
        results = []
        worker.finished.connect(results.append)
        worker.run_once()
        self.assertEqual(len(results), 1)
        out = results[0]
        self.assertTrue(out["multi"])
        self.assertEqual(out["platforms"][None]["failed"], 1)
        self.assertEqual(out["platforms"][PLATFORM_SXJOB]["inserted"], 1)
        self.assertIsNotNone(self.repo.find_external("sxjob:9001"))

    def test_worker_sxjob_failure_not_affect_hnwb(self):
        self._seed_hnwb("R2-WK")
        # R3 豁免调整（§5）：故障注入改为持续（times=999），确保 sxjob 客户端
        # 退避重试耗尽后仍失败——隔离测试意图是"平台故障不拖垮另一平台"，
        # 单次故障会被新增重试机制恢复，不再符合测试意图。
        self.state.arm("500", times=999)
        main = self._hnwb_sync()
        sx = self.make_sync()
        worker = SyncWorker(main, extra_services={PLATFORM_SXJOB: sx})
        results = []
        worker.finished.connect(results.append)
        worker.run_once()
        out = results[0]
        self.assertEqual(out["platforms"][None]["inserted"], 1)
        self.assertEqual(out["platforms"][PLATFORM_SXJOB]["failed"], 1)

    def test_worker_non_sync_error_isolated(self):
        class Boom:
            def sync_now(self):
                raise RuntimeError("boom（测试）")
        main = SyncService(self.repo, adapter=MockTaskAdapter(),
                           node_service=self.node, api_config=self.api_config_h)
        worker = SyncWorker(main, extra_services={PLATFORM_SXJOB: Boom()})
        results = []
        worker.finished.connect(results.append)
        worker.run_once()
        out = results[0]
        self.assertEqual(out["platforms"][PLATFORM_SXJOB], {"error": "boom（测试）", "failed": 1})
        self.assertIn("fetched", out["platforms"][None])   # 主平台正常完成

    def test_worker_unconfigured_platform_skipped(self):
        main = SyncService(self.repo, adapter=MockTaskAdapter(),
                           node_service=self.node, api_config=self.api_config_h)
        unconfigured = SyncService(self.repo, adapter=None, node_service=self.node,
                                   api_config=self.api_config_sx)
        worker = SyncWorker(main, extra_services={PLATFORM_SXJOB: unconfigured})
        results = []
        worker.finished.connect(results.append)
        worker.run_once()
        out = results[0]
        self.assertEqual(list(out["platforms"].keys()), [None])   # 未配置平台键不出现

    def test_worker_no_extras_legacy_shape(self):
        main = SyncService(self.repo, adapter=MockTaskAdapter(),
                           node_service=self.node, api_config=self.api_config_h)
        worker = SyncWorker(main)
        results = []
        worker.finished.connect(results.append)
        worker.run_once()
        self.assertNotIn("multi", results[0])
        self.assertIn("fetched", results[0])


# ---------------------------------------------------------------- DPAPI fail closed

class SecurityFailClosedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "sec.db")
        self.repo = TaskRepository(self.db)
        self.cfg_h = ApiConfigService(self.repo, PLATFORM_HNWB)
        self.cfg_s = ApiConfigService(self.repo, PLATFORM_SXJOB)

    def tearDown(self):
        self.tmp.cleanup()

    def test_protect_raises_when_dpapi_unavailable(self):
        with patch("taskpilot.services.security_store.DPAPI_AVAILABLE", False):
            with self.assertRaises(SecretStoreError):
                protect_secret("some-key")

    def test_save_hnwb_rejected_no_plaintext_fallback(self):
        # 迁移预置 api_config 默认值；拒绝保存后必须保持原样（无半写）
        before = self.repo.get_setting("api_config")
        with patch("taskpilot.services.security_store.DPAPI_AVAILABLE", False):
            with self.assertRaises(SecretStoreError):
                self.cfg_h.save_config("https://example.com/openapi", "new-key")
        self.assertEqual(self.repo.get_setting("api_config"), before)
        self.assertNotIn("new-key", self.repo.get_setting("api_config") or "")

    def test_save_sxjob_rejected_no_plaintext_fallback(self):
        with patch("taskpilot.services.security_store.DPAPI_AVAILABLE", False):
            with self.assertRaises(SecretStoreError):
                self.cfg_s.save_config("https://example.com/openapi", "new-key")
        self.assertIsNone(self.repo.get_setting("api_config_sxjob"))

    def test_existing_config_preserved_on_reject(self):
        if sys.platform != "win32":
            self.skipTest("DPAPI 仅 Windows")
        self.cfg_h.save_config("https://example.com/openapi", TEST_KEY)
        before = self.repo.get_setting("api_config")
        with patch("taskpilot.services.security_store.DPAPI_AVAILABLE", False):
            with self.assertRaises(SecretStoreError):
                self.cfg_h.save_config("https://example.com/openapi", "another-key")
        self.assertEqual(self.repo.get_setting("api_config"), before)

    def test_empty_key_save_allowed(self):
        with patch("taskpilot.services.security_store.DPAPI_AVAILABLE", False):
            cfg = self.cfg_h.save_config("https://example.com/openapi", "")
        self.assertEqual(cfg["api_key"], "")
        self.assertFalse(cfg["key_encrypted"])

    def test_legacy_plaintext_readable(self):
        self.repo.set_setting("api_config", json.dumps(
            {"api_key": "legacy-plaintext-key", "key_encrypted": False}))
        cfg = self.cfg_h.get_config()
        self.assertEqual(cfg["api_key"], "legacy-plaintext-key")
        self.assertFalse(cfg["key_encrypted"])

    def test_legacy_plaintext_upgraded_on_save(self):
        if sys.platform != "win32":
            self.skipTest("DPAPI 仅 Windows")
        self.repo.set_setting("api_config", json.dumps(
            {"api_key": "legacy-plaintext-key", "key_encrypted": False}))
        self.cfg_h.save_config("https://example.com/openapi", "legacy-plaintext-key")
        raw = self.repo.get_setting("api_config")
        self.assertNotIn("legacy-plaintext-key", raw)
        cfg = self.cfg_h.get_config()
        self.assertTrue(cfg["key_encrypted"])
        self.assertEqual(cfg["api_key"], "legacy-plaintext-key")


# ---------------------------------------------------------------- UI 双平台（offscreen）

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QCoreApplication
    PYSIDE_AVAILABLE = True
except ImportError:
    PYSIDE_AVAILABLE = False

if PYSIDE_AVAILABLE:
    from contextlib import contextmanager
    from taskpilot.ui.main_window import MainWindow

    def _pump(seconds=0.05):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.005)

    def _wait_until(predicate, timeout=10.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            QCoreApplication.processEvents()
            time.sleep(0.01)
        return predicate()

    @contextmanager
    def patch_qmessagebox():
        with patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning"), \
                patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            yield
else:
    from contextlib import contextmanager

    @contextmanager
    def patch_qmessagebox():
        yield


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 未安装：UI 双平台测试跳过（未验证）")
class UiDualPlatformTests(SxjobStubBase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        # sxjob 配置齐备 → MainWindow 装配 SxjobApiAdapter；hnwb 未配置 → MockTaskAdapter
        self.api_config_sx.save_config(self.base, TEST_KEY_SX)
        with patch_qmessagebox():
            self.win = MainWindow(self.repo)
            _pump(0.02)
        self.win.schedule_timer.stop()
        self.win.sync_timer.stop()

    def tearDown(self):
        self.win.schedule_timer.stop()
        self.win.sync_timer.stop()
        self.win.scheduler_runner.stop(wait_ms=5000)
        self.win.sync_runner.stop(wait_ms=5000)
        self.win.platform_runner.stop(wait_ms=5000)
        self.win.deleteLater()
        _pump(0.05)
        super().tearDown()

    def test_window_assembles_per_platform_adapters(self):
        self.assertIsInstance(self.win.sync_services[PLATFORM_SXJOB].adapter, SxjobApiAdapter)
        self.assertIsInstance(self.win.sync.adapter, MockTaskAdapter)

    def test_sync_page_platform_switch(self):
        page = self.win.pages["sync"]
        self.assertEqual(page.platform_combo.currentData(), PLATFORM_HNWB)
        self.assertIs(page._cfg(), self.win.api_configs[PLATFORM_HNWB])
        page.platform_combo.setCurrentIndex(1)
        self.assertEqual(page.platform_combo.currentData(), PLATFORM_SXJOB)
        self.assertIs(page._cfg(), self.win.api_configs[PLATFORM_SXJOB])
        self.assertTrue(page.api_mode.isHidden())   # sxjob 无模拟服务，模式行隐藏
        self.assertIn("sxjob.net 职位平台只读", page.mock_banner.text())
        self.assertIn("sxjob.net 职位平台只读模式", page.subtitle.text())
        page.platform_combo.setCurrentIndex(0)
        self.assertFalse(page.api_mode.isHidden())
        self.assertIn("不是真实业务平台", page.mock_banner.text())

    def test_multi_sync_table_platform_column(self):
        self.state.jobs = [make_sxjob_job(9001)]
        with patch_qmessagebox():
            self.win.manual_sync()
            self.assertTrue(_wait_until(lambda: not self.win._manual_sync_pending, timeout=15.0))
        row = self.repo.find_external("sxjob:9001")
        self.assertIsNotNone(row)
        self.assertEqual(row["status"], "paused")
        self.assertEqual(self.win.table.columnCount(), 13)
        found = False
        for i in range(self.win.table.rowCount()):
            if self.win.table.item(i, 9).text() == "sxjob:9001":
                self.assertEqual(self.win.table.item(i, 12).text(), "sxjob")
                found = True
        self.assertTrue(found)

    def test_group_page_platform_switch_and_sxjob_no_group_api(self):
        page = self.win.pages["groups"]
        page.ext_platform_combo.setCurrentIndex(1)
        self.assertIs(page._ext_service(), self.win.group_mappings[PLATFORM_SXJOB])
        with patch.object(QMessageBox, "information"):
            self.assertIsNone(page._real_client_or_none())   # sxjob 无群接口，不伪造


if __name__ == "__main__":
    unittest.main()