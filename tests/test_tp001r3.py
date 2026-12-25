"""TP-API-001-R3（0.1.8-R3）专项测试：统一递归脱敏 / 业务时区 / 状态映射 / sxjob 分页节流。

真实性边界（必须遵守）：
- 全部使用**虚构合成数据**与**本地桩 HTTP 服务**（127.0.0.1 随机端口，仅 GET）；
  桩测试不是真实平台验证。hnwb 真实只读取证待轮换 Key（明确标记未完成）。
- 脱敏前后对照样例为合成样例（任务书 §2 要求），同步生成
  docs/脱敏前后对照样例_TP-API-001-R3.md。
- 运行环境要求：NO_PROXY="127.0.0.1,localhost"（防系统代理截获环回）。
- 旧测试最小调整见 docs/测试豁免记录_TP-API-001-R3.md（不删除不放宽）。

覆盖任务书：
§2 多层混合嵌套/大小写驼峰下划线别名/空值/恶意超长/白名单最小化/文本脱敏；
§3 ISO8601/Z/offset/无时区规则＋模拟 UTC/Shanghai/LA 系统时区结果一致；
§4 数字状态 1~7 逐个＋未知/null/字符串数字＋回退跳变保护＋引擎入库；
§5 429+Retry-After/5xx/超时退避重试、重试耗尽、分页前进/重复页/空页/
   total 变化/重复 ID/max_records/单页失败部分进度诊断/两平台限流隔离。
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from taskpilot.security_utils import (
    CREDENTIAL_KEYS, PERSONAL_KEYS, MAX_DEPTH, MAX_STRING_LEN, MAX_TEXT_LEN,
    normalize_key, is_sensitive_key, sanitize_payload, redact_credentials,
    sanitize_text, safe_error_text)
from taskpilot.time_utils import (
    BUSINESS_TZ, business_now, business_now_str, to_business_naive, to_business_iso)
from taskpilot.adapters.real_api_adapter import map_real_status, REAL_STATUS_MAP
from taskpilot.adapters.sxjob_api_adapter import (
    SxjobApiAdapter, SxjobReadonlyClient, SXJOB_JOB_KEEP_KEYS)
from taskpilot.database import Database
from taskpilot.models import Task
from taskpilot.repository import TaskRepository
from taskpilot.services.external_status_service import ExternalStatusService
from taskpilot.services.node_service import NodeService
from taskpilot.services.sync_service import SyncError, SyncErrorKind

try:
    from tests.test_real_api_tp001r2 import (
        SxjobStubBase, _SxStubState, _SxStubHandler, make_sxjob_job, TEST_KEY_SX)
except ImportError:  # pragma: no cover - 直接以 tests 目录为 cwd 运行时
    from test_real_api_tp001r2 import (
        SxjobStubBase, _SxStubState, _SxStubHandler, make_sxjob_job, TEST_KEY_SX)

REPO_ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- §2 递归脱敏

class SanitizePayloadTests(unittest.TestCase):
    def test_multi_layer_mixed_nested(self):
        """dict/list/嵌套数组混合任意深度全覆盖。"""
        payload = {
            "id": 1, "title": "演示任务（虚构）",
            "meta": {"api_key": "SECRET-1", "nested": [
                {"Token": "SECRET-2", "items": [{"PASSWORD": "SECRET-3", "ok": 1}]},
                [{"authorization": "SECRET-4"}, {"contact_mobile": "13800000000"}],
            ]},
            "list": [{"secret": "SECRET-5"}, "plain"],
        }
        out = sanitize_payload(payload)
        text = json.dumps(out, ensure_ascii=False)
        for secret in ("SECRET-1", "SECRET-2", "SECRET-3", "SECRET-4", "SECRET-5",
                       "13800000000"):
            self.assertNotIn(secret, text)
        self.assertEqual(out["id"], 1)
        self.assertEqual(out["title"], "演示任务（虚构）")
        self.assertEqual(out["meta"]["nested"][0]["items"][0]["ok"], 1)
        self.assertEqual(out["list"][1], "plain")

    def test_case_camel_underscore_aliases(self):
        """大小写/驼峰/下划线/连字符归一化匹配。"""
        payload = {"ApiKey": "s1", "API_KEY": "s2", "api-key": "s3", "api key": "s4",
                   "contactName": "张三（虚构）", "Contact_Mobile": "13800000001",
                   "OWNER-NAME": "李四（虚构）", "eMail": "a@b.com",
                   "IdCard": "110101199001011234", "ClientIp": "10.1.2.3",
                   "keep": "业务值"}
        out = sanitize_payload(payload)
        self.assertEqual(out, {"keep": "业务值"})
        self.assertEqual(normalize_key("API_KEY"), "apikey")
        self.assertEqual(normalize_key("contactName"), "contactname")
        self.assertTrue(is_sensitive_key("Refresh-Token"))
        self.assertFalse(is_sensitive_key("title"))

    def test_personal_and_credential_coverage(self):
        """任务书列举的个人字段类别全覆盖（合成值）。"""
        payload = {
            "real_name": "张三（虚构）", "contact": "李四（虚构）", "linkman": "王五（虚构）",
            "nickname": "演示昵称", "username": "demo_user",
            "mobile": "13800000002", "telephone": "0551-1234567", "tel": "1234567",
            "email": "demo@example.com", "id_card": "110101199001011234",
            "cert_no": "CERT-001", "address": "演示地址（虚构）", "ip": "10.0.0.9",
            "wechat": "wx_demo", "weixin": "wx_demo2", "qq": "12345678",
            "owner": "wxid_owner_demo", "owner_name": "演示群主（虚构）",
            "cookie": "session=abc", "access_token": "t1", "refresh_token": "t2",
            "app_secret": "s", "client_secret": "s", "private_key": "k",
            "title": "职位名（业务保留）", "name": "群名（业务保留）",
        }
        out = sanitize_payload(payload)
        self.assertEqual(set(out.keys()), {"title", "name"})

    def test_business_keys_not_stripped(self):
        """wxid/to_wxids/chat_id/title/name 等业务必需键不被误剔（单节点/群映射依赖）。"""
        payload = {"wxid": "wxid_r3_demo", "to_wxids": ["wrChatA", "wrChatB"],
                   "chat_id": "wrChatA", "title": "演示任务", "name": "演示群（虚构）",
                   "message": "演示消息", "push_start_at": "2099-01-01T09:00:00+08:00"}
        out = sanitize_payload(payload)
        self.assertEqual(out, payload)

    def test_whitelist_minimization(self):
        """白名单模式：未知键任意深度全丢弃；白名单业务键优先于个人启发式；凭据绝对剔除。"""
        payload = {"id": 7, "title": "演示职位", "address": "工作地点（业务）",
                   "name": "职位名（业务）", "contact_name": "张三（虚构）",
                   "api_key": "SECRET", "unknown_field": "x",
                   "nested": {"id": 8, "secret": "SECRET-2", "mystery": {"a": 1}}}
        out = sanitize_payload(payload, keep_keys=SXJOB_JOB_KEEP_KEYS)
        self.assertEqual(out["id"], 7)
        self.assertEqual(out["address"], "工作地点（业务）")   # 白名单覆盖个人启发式
        self.assertEqual(out["name"], "职位名（业务）")
        self.assertNotIn("contact_name", out)
        self.assertNotIn("api_key", out)          # 凭据白名单也不放行
        self.assertNotIn("unknown_field", out)
        # 白名单最小化：nested 本身不在白名单 → 整层丢弃（fail closed，
        # 不猜测未知嵌套结构的业务含义；凭据在任何深度都不保留）
        self.assertNotIn("nested", out)
        # 白名单显式含凭据键时仍绝对剔除
        out2 = sanitize_payload({"api_key": "S", "id": 1}, keep_keys={"api_key", "id"})
        self.assertEqual(out2, {"id": 1})

    def test_empty_and_null_values(self):
        payload = {"a": None, "b": "", "c": [], "d": {}, "mobile": None,
                   "api_key": "", "keep": 0, "flag": False}
        out = sanitize_payload(payload)
        self.assertEqual(out, {"a": None, "b": "", "c": [], "d": {}, "keep": 0, "flag": False})
        self.assertEqual(sanitize_payload(None), None)
        self.assertEqual(sanitize_payload(""), "")
        self.assertEqual(sanitize_payload(123), 123)

    def test_malicious_overlong_string(self):
        long = "x" * (MAX_STRING_LEN + 5000)
        out = sanitize_payload({"blob": long, "list": [long]})
        self.assertLess(len(out["blob"]), len(long))
        self.assertIn("已截断", out["blob"])
        self.assertIn("已截断", out["list"][0])

    def test_malicious_overdeep_nested(self):
        obj = {"leaf": 1}
        for _ in range(MAX_DEPTH + 10):
            obj = {"nested": obj}
        out = sanitize_payload(obj)
        text = json.dumps(out, ensure_ascii=False)
        self.assertIn("已省略", text)   # 超深占位，不栈溢出

    def test_input_not_mutated(self):
        payload = {"api_key": "S", "nested": [{"token": "T", "ok": 1}]}
        snapshot = json.dumps(payload, sort_keys=True)
        sanitize_payload(payload)
        redact_credentials(payload)
        self.assertEqual(json.dumps(payload, sort_keys=True), snapshot)

    def test_redact_credentials_compat(self):
        """R2 redact_sensitive 语义兼容：仅凭据递归、tuple→list、个人字段保留。"""
        payload = {"API_KEY": "S", "list": ({"Token": "T", "contact_name": "张三（虚构）"},)}
        out = redact_credentials(payload)
        self.assertNotIn("API_KEY", out)
        self.assertIsInstance(out["list"], list)
        self.assertNotIn("Token", out["list"][0])
        self.assertEqual(out["list"][0]["contact_name"], "张三（虚构）")  # 个人字段此层不剔


class SanitizeTextTests(unittest.TestCase):
    def test_json_whole_text(self):
        text = json.dumps({"api_key": "SECRET", "data": [{"mobile": "13800000000"}]},
                          ensure_ascii=False)
        out = sanitize_text(text)
        self.assertNotIn("SECRET", out)
        self.assertNotIn("13800000000", out)
        self.assertIsInstance(json.loads(out), dict)

    def test_kv_pairs_colon_and_equal(self):
        text = '失败详情 api_key=SECRET-1 "token": "SECRET-2" password=\'SECRET-3\' 其他=保留'
        out = sanitize_text(text)
        for s in ("SECRET-1", "SECRET-2", "SECRET-3"):
            self.assertNotIn(s, out)
        self.assertIn("[已脱敏]", out)
        self.assertIn("其他=保留", out)
        self.assertIn("api_key=", out)   # 分隔符重建正确
        self.assertIn('"token": ', out)

    def test_bare_personal_values(self):
        text = "联系 13912345678 或 demo@example.com，证件 110101199001011234，IP 192.168.1.100"
        out = sanitize_text(text)
        self.assertNotIn("13912345678", out)
        self.assertNotIn("demo@example.com", out)
        self.assertNotIn("110101199001011234", out)
        self.assertNotIn("192.168.1.100", out)
        self.assertIn("[手机号已脱敏]", out)
        self.assertIn("[邮箱已脱敏]", out)
        self.assertIn("[证件号已脱敏]", out)
        self.assertIn("[IP已脱敏]", out)

    def test_overlong_text_truncated(self):
        out = sanitize_text("a" * (MAX_TEXT_LEN + 3000))
        self.assertLess(len(out), MAX_TEXT_LEN + 3000)
        self.assertIn("已截断", out)

    def test_safe_error_text(self):
        exc = RuntimeError('服务端回显 {"api_key": "SECRET", "mobile": "13800000000"}')
        out = safe_error_text(exc)
        self.assertNotIn("SECRET", out)
        self.assertNotIn("13800000000", out)
        self.assertIn("RuntimeError", out)
        self.assertEqual(sanitize_text(None), "")


# ---------------------------------------------------------------- §3 业务时区

class TimezoneTests(unittest.TestCase):
    def test_iso_offset_conversion(self):
        self.assertEqual(to_business_naive("2026-12-23T01:00:00Z"), "2026-12-23T09:00:00")
        self.assertEqual(to_business_naive("2026-12-23T01:00:00z"), "2026-12-23T09:00:00")
        self.assertEqual(to_business_naive("2026-12-23T09:00:00+08:00"), "2026-12-23T09:00:00")
        self.assertEqual(to_business_naive("2026-12-22T20:00:00-05:00"), "2026-12-23T09:00:00")

    def test_naive_interpreted_as_business_tz(self):
        # 无时区按平台文档口径＝北京时间解释：墙钟不变，仅归一格式
        self.assertEqual(to_business_naive("2026-12-23 09:00:00"), "2026-12-23T09:00:00")
        self.assertEqual(to_business_naive("2026-12-23T09:00:00"), "2026-12-23T09:00:00")

    def test_empty_and_invalid_passthrough(self):
        self.assertEqual(to_business_naive(""), "")
        self.assertEqual(to_business_naive(None), "")
        self.assertEqual(to_business_naive("不是时间"), "不是时间")

    def test_to_business_iso(self):
        self.assertEqual(to_business_iso("2026-12-23T01:00:00Z"), "2026-12-23T09:00:00+08:00")
        self.assertEqual(to_business_iso("2026-12-23T09:00:00"), "2026-12-23T09:00:00+08:00")

    def test_business_now_shape(self):
        now = business_now()
        self.assertIsNotNone(now.tzinfo)
        self.assertEqual(now.utcoffset(), timedelta(hours=8))
        s = business_now_str()
        datetime.strptime(s, "%Y-%m-%dT%H:%M:%S")   # 存储格式可解析

    def test_system_timezone_independence_inprocess(self):
        """模拟系统时区环境变量/本地时间函数变化：转换结果必须完全一致。"""
        inputs = ["2026-12-23T01:00:00Z", "2026-12-22T20:00:00-05:00",
                  "2026-12-23T09:00:00+08:00", "2026-12-23 09:00:00"]
        expected = [to_business_naive(v) for v in inputs]
        for tz_name in ("UTC", "Asia/Shanghai", "America/Los_Angeles"):
            with patch.dict(os.environ, {"TZ": tz_name}):
                with patch("time.timezone", 0 if tz_name == "UTC" else -28800):
                    got = [to_business_naive(v) for v in inputs]
                    self.assertEqual(got, expected, f"系统时区模拟 {tz_name} 下结果漂移")

    def test_system_timezone_independence_subprocess(self):
        """子进程分别设 TZ=UTC/Shanghai/LA 运行同一转换：输出完全一致。"""
        script = (
            "from taskpilot.time_utils import to_business_naive;"
            "print('|'.join(to_business_naive(v) for v in "
            "['2026-12-23T01:00:00Z','2026-12-22T20:00:00-05:00',"
            "'2026-12-23T09:00:00+08:00','2026-12-23 09:00:00']))")
        outputs = []
        for tz_name in ("UTC", "Asia/Shanghai", "America/Los_Angeles"):
            env = dict(os.environ, TZ=tz_name, PYTHONPATH=str(REPO_ROOT))
            proc = subprocess.run([sys.executable, "-X", "utf8", "-c", script],
                                  capture_output=True, text=True, env=env,
                                  cwd=str(REPO_ROOT), timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            outputs.append(proc.stdout.strip())
        self.assertEqual(len(set(outputs)), 1, f"三种系统时区输出不一致：{outputs}")
        self.assertEqual(outputs[0],
                         "2026-12-23T09:00:00|2026-12-23T09:00:00|"
                         "2026-12-23T09:00:00|2026-12-23T09:00:00")


# ---------------------------------------------------------------- §4 状态映射

class StatusMappingR3Tests(unittest.TestCase):
    def test_full_table_1_to_7(self):
        expected = {1: "paused", 2: "pending", 3: "sending", 4: "completed",
                    5: "cancelled", 6: "stopped", 7: "sending"}
        self.assertEqual(REAL_STATUS_MAP, expected)
        for num, mapped in expected.items():
            got, reason = map_real_status(num)
            self.assertEqual(got, mapped)
            self.assertEqual(map_real_status(str(num)), (got, reason))  # 字符串数字一致

    def test_unknown_null_empty_fail_closed(self):
        for value in (99, -1, 0, None, "", "   "):
            mapped, reason = map_real_status(value)
            self.assertEqual(mapped, "paused")
            self.assertIn("状态待核验", reason)
        self.assertIn("未知平台数字状态 99", map_real_status(99)[1])

    def test_string_status_passthrough(self):
        self.assertEqual(map_real_status("completed"), ("completed", ""))
        self.assertEqual(map_real_status("CANCELLED"), ("cancelled", ""))
        mapped, reason = map_real_status("weird_state")
        self.assertEqual(mapped, "weird_state")   # 透传，由状态服务落 paused
        self.assertEqual(reason, "")

    def test_sending_reasons_safety(self):
        for num, label in ((3, "推送中"), (7, "重推中")):
            mapped, reason = map_real_status(num)
            self.assertEqual(mapped, "sending")
            self.assertIn(label, reason)
            self.assertIn("不得当作等待任务再次发送", reason)

    def test_initial_local_status_sending_not_schedulable(self):
        svc = ExternalStatusService.__new__(ExternalStatusService)  # 无需 repo
        local, note = svc.initial_local_status("sending")
        self.assertEqual(local, "paused")          # 在途态不可调度
        self.assertIn("未知外部状态", note)
        local, note = svc.initial_local_status("pending")
        self.assertEqual((local, note), ("pending", ""))


class StatusRegressionGuardTests(unittest.TestCase):
    """回退/跳变保护：终态不复活、在途发送不打断（repository 条件更新）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "tp_r3_status.db")
        self.repo = TaskRepository(self.db)
        self.svc = ExternalStatusService(self.repo)

    def tearDown(self):
        self.tmp.cleanup()

    def _make(self, status, external="pending"):
        return self.repo.create(Task(external_task_id=f"R3-G-{status}", wxid="wxid_r3_demo",
                                     group_name="演示群（虚构）", message="演示消息",
                                     scheduled_at="2099-01-01T09:00:00", status=status,
                                     external_status=external, source="api"))

    def test_completed_not_revived_by_pending(self):
        tid = self._make("completed", "completed")
        out = self.svc.apply_external_status(tid, "pending", reason="平台回退跳变（测试）")
        self.assertFalse(out["changed"])
        self.assertEqual(self.repo.get(tid)["status"], "completed")

    def test_cancelled_not_revived(self):
        tid = self._make("cancelled", "cancelled")
        out = self.svc.apply_external_status(tid, "pending")
        self.assertFalse(out["changed"])
        self.assertEqual(self.repo.get(tid)["status"], "cancelled")

    def test_paused_to_pending_allowed(self):
        tid = self._make("paused", "paused")
        out = self.svc.apply_external_status(tid, "pending")
        self.assertTrue(out["changed"])
        self.assertEqual(self.repo.get(tid)["status"], "pending")

    def test_sending_not_interrupted(self):
        tid = self._make("sending", "sending")
        out = self.svc.apply_external_status(tid, "cancelled")
        self.assertFalse(out["changed"])
        self.assertEqual(self.repo.get(tid)["status"], "sending")

    def test_stopped_to_completed_allowed(self):
        # stopped 在 allowed_from 内：平台超时后确认完成可推进（非复活为可执行）
        tid = self._make("stopped", "stopped")
        out = self.svc.apply_external_status(tid, "completed")
        self.assertTrue(out["changed"])
        self.assertEqual(self.repo.get(tid)["status"], "completed")


# ---------------------------------------------------------------- §5 sxjob 节流

class _R3SxHandler(_SxStubHandler):
    """R3 扩展桩：Retry-After 头 / offset 回显异常 / 重复页 / total 变化 / 重复 ID。

    全部为虚构故障注入（只读 GET）；正常分页行为与 R2 桩一致。
    """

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
            if kind == "429_ra":
                data = json.dumps({"code": 429, "message": "请求过于频繁（桩）"},
                                  ensure_ascii=False).encode("utf-8")
                self.send_response(429)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Retry-After", str(getattr(state, "retry_after", "1")))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if kind in ("429", "500", "401", "badjson"):
                return self._legacy_fault(kind)
        if not has_key:
            return self._send(422, {"code": 90006, "message": "该密钥无权访问此接口"})
        if parsed.path == "/job/list":
            limit = int(query.get("limit", 20))
            offset = int(query.get("offset", 0))
            mode = getattr(state, "mode", None)
            if mode == "echo_bad":
                page = state.jobs[offset:offset + limit]
                return self._send(200, {"code": 200,
                                        "data": {"limit": limit, "offset": 0,
                                                 "total": len(state.jobs), "list": page}})
            if mode == "repeat_page":
                page = state.jobs[0:limit]   # 每页都返回第一页（首条 ID 相同）
                return self._send(200, {"code": 200,
                                        "data": {"limit": limit, "offset": offset,
                                                 "total": len(state.jobs), "list": page}})
            if mode == "dup_ids":
                page = state.jobs[offset:offset + limit]
                if offset > 0 and page:
                    page = [dict(state.jobs[0])] + page[1:]   # 跨页重复首条 ID（整页序列不同）
                return self._send(200, {"code": 200,
                                        "data": {"limit": limit, "offset": offset,
                                                 "total": len(state.jobs), "list": page}})
            if mode == "repeat_full":
                page = state.jobs[0:limit]   # 每页返回完全相同的第一页（整页 ID 序列一致）
                return self._send(200, {"code": 200,
                                        "data": {"limit": limit, "offset": offset,
                                                 "total": len(state.jobs), "list": page}})
            if mode == "total_change":
                page = state.jobs[offset:offset + limit]
                total = len(state.jobs) + (100 if offset > 0 else 0)
                return self._send(200, {"code": 200,
                                        "data": {"limit": limit, "offset": offset,
                                                 "total": total, "list": page}})
            page = state.jobs[offset:offset + limit]
            return self._send(200, {"code": 200,
                                    "data": {"limit": limit, "offset": offset,
                                             "order": ["-id"],
                                             "total": len(state.jobs), "list": page}})
        return self._send(404, {"code": 404, "message": "未知路径（桩）"})

    def _legacy_fault(self, kind):
        if kind == "429":
            return self._send(429, {"code": 429, "message": "请求过于频繁（桩）"})
        if kind == "500":
            return self._send(500, {"code": 500, "message": "服务内部错误（桩）"})
        if kind == "401":
            return self._send(401, {"code": 401, "message": "未授权（桩）"})
        return self._send(200, raw=b"{not-valid-json")


class _R3SxBase(SxjobStubBase):
    """换用 R3 扩展桩（Retry-After/分页异常注入），其余夹具与 R2 基类一致。"""

    def setUp(self):
        os.environ["NO_PROXY"] = "127.0.0.1,localhost"
        os.environ["no_proxy"] = "127.0.0.1,localhost"
        self.state = _SxStubState()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _R3SxHandler)
        self.httpd.stub_state = self.state
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.client = SxjobReadonlyClient(self.base, TEST_KEY_SX, timeout=5, max_retries=0)
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "tp_r3_sx.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure("wxid_r1_demo_node")
        from taskpilot.services.api_config_service import ApiConfigService, PLATFORM_SXJOB
        self.api_config_sx = ApiConfigService(self.repo, PLATFORM_SXJOB)

    def make_adapter(self, page_limit=2, **kw):
        params = dict(timeout=5, page_limit=page_limit, repo=self.repo,
                      node_service=self.node, request_interval=0,
                      max_retries=2, backoff_base=0.01, backoff_cap=0.05)
        params.update(kw)
        base = params.pop("base_url", self.base)
        return SxjobApiAdapter(base, TEST_KEY_SX, **params)


class SxjobThrottleTests(_R3SxBase):
    """退避重试专项（生产默认参数的小值等价配置，测试提速）。"""

    def make_client(self, **kw):
        params = dict(timeout=5, max_retries=3, backoff_base=0.01, backoff_cap=0.05)
        params.update(kw)
        return SxjobReadonlyClient(self.base, TEST_KEY_SX, **params)

    def test_429_retry_then_success(self):
        self.state.jobs = [make_sxjob_job(9101)]
        self.state.arm("429", times=2)
        client = self.make_client()
        out = client.job_list()
        self.assertEqual(out["code"], 200)
        self.assertEqual(len(self.state.requests), 3)   # 2 次限流＋1 次成功

    def test_429_retry_after_respected(self):
        self.state.jobs = [make_sxjob_job(9102)]
        self.state.retry_after = "1"
        self.state.arm("429_ra", times=1)
        client = self.make_client(backoff_cap=2.0)
        start = time.monotonic()
        out = client.job_list()
        elapsed = time.monotonic() - start
        self.assertEqual(out["code"], 200)
        self.assertGreaterEqual(elapsed, 0.9)   # 尊重 Retry-After≈1 秒

    def test_429_retry_after_over_cap_gives_up(self):
        self.state.retry_after = "30"
        self.state.arm("429_ra", times=99)
        client = self.make_client(backoff_cap=0.05)
        with self.assertRaises(SyncError) as ctx:
            client.job_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.SERVER)
        self.assertIn("Retry-After", str(ctx.exception))
        self.assertEqual(len(self.state.requests), 1)   # 不长时间挂起，立即放弃

    def test_5xx_backoff_retry_then_success(self):
        self.state.jobs = [make_sxjob_job(9103)]
        self.state.arm("500", times=2)
        client = self.make_client()
        out = client.job_list()
        self.assertEqual(out["code"], 200)
        self.assertEqual(len(self.state.requests), 3)

    def test_timeout_retry_then_success(self):
        self.state.jobs = [make_sxjob_job(9104)]
        self.state.arm("500", times=1, hang=1.0)
        client = self.make_client(timeout=0.3)
        out = client.job_list()
        self.assertEqual(out["code"], 200)

    def test_retries_exhausted_raises_with_count(self):
        self.state.arm("500", times=99)
        client = self.make_client(max_retries=2)
        with self.assertRaises(SyncError) as ctx:
            client.job_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.SERVER)
        self.assertIn("已重试 2 次", str(ctx.exception))
        self.assertEqual(len(self.state.requests), 3)   # 1＋2 次重试

    def test_auth_not_retried(self):
        self.state.arm("401", times=99)
        client = self.make_client()
        with self.assertRaises(SyncError) as ctx:
            client.job_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.AUTH)
        self.assertEqual(len(self.state.requests), 1)

    def test_format_not_retried(self):
        self.state.arm("badjson", times=99)
        client = self.make_client()
        with self.assertRaises(SyncError) as ctx:
            client.job_list()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertEqual(len(self.state.requests), 1)

    def test_no_key_leak_in_retry_errors(self):
        self.state.arm("500", times=99)
        client = self.make_client(max_retries=1)
        with self.assertRaises(SyncError) as ctx:
            client.job_list()
        self.assertNotIn(TEST_KEY_SX, str(ctx.exception))


class SxjobPaginationGuardTests(_R3SxBase):
    def test_normal_multi_page(self):
        self.state.jobs = [make_sxjob_job(i) for i in range(9201, 9206)]  # 5 条
        records = self.make_adapter(page_limit=2).fetch_tasks()
        self.assertEqual(len(records), 5)
        self.assertEqual(len(self.state.requests), 3)   # 2+2+1

    def test_request_interval_configurable(self):
        self.state.jobs = [make_sxjob_job(i) for i in range(9211, 9216)]
        adapter = self.make_adapter(page_limit=2, request_interval=0.15)
        start = time.monotonic()
        adapter.fetch_tasks()
        elapsed = time.monotonic() - start
        self.assertGreaterEqual(elapsed, 0.25)   # 至少 2 次页间间隔

    def test_offset_echo_mismatch_fails(self):
        self.state.jobs = [make_sxjob_job(i) for i in range(9221, 9226)]
        self.state.mode = "echo_bad"
        with self.assertRaises(SyncError) as ctx:
            self.make_adapter(page_limit=2).fetch_tasks()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertIn("offset 未前进", str(ctx.exception))

    def test_repeat_page_detected(self):
        self.state.jobs = [make_sxjob_job(i) for i in range(9231, 9236)]
        self.state.mode = "repeat_page"
        with self.assertRaises(SyncError) as ctx:
            self.make_adapter(page_limit=2).fetch_tasks()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertIn("重复页", str(ctx.exception))

    def test_duplicate_ids_deduped(self):
        self.state.jobs = [make_sxjob_job(i) for i in range(9241, 9246)]  # 5 条
        self.state.mode = "dup_ids"
        records = self.make_adapter(page_limit=2).fetch_tasks()
        ids = [r.get("external_task_id") for r in records]
        self.assertEqual(len(ids), len(set(ids)))   # 无重复 ID
        self.assertEqual(len(records), 3)           # 第 2/3 页首条跨页重复均被跳过，其余保留

    def test_repeat_full_page_sequence_detected(self):
        self.state.jobs = [make_sxjob_job(i) for i in range(9236, 9241)]
        self.state.mode = "repeat_full"
        with self.assertRaises(SyncError) as ctx:
            self.make_adapter(page_limit=2).fetch_tasks()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertIn("重复页", str(ctx.exception))

    def test_total_change_continues(self):
        self.state.jobs = [make_sxjob_job(i) for i in range(9251, 9256)]
        self.state.mode = "total_change"
        records = self.make_adapter(page_limit=2).fetch_tasks()
        self.assertEqual(len(records), 5)   # total 变化告警不中断，以最新值为准

    def test_empty_list_terminates(self):
        self.state.jobs = []
        records = self.make_adapter(page_limit=2).fetch_tasks()
        self.assertEqual(records, [])
        self.assertEqual(len(self.state.requests), 1)

    def test_max_records_protection(self):
        self.state.jobs = [make_sxjob_job(i) for i in range(9261, 9271)]  # 10 条
        with self.assertRaises(SyncError) as ctx:
            self.make_adapter(page_limit=2, max_records=4).fetch_tasks()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertIn("保护上限", str(ctx.exception))

    def test_mid_page_failure_partial_diagnostic(self):
        self.state.jobs = [make_sxjob_job(i) for i in range(9281, 9291)]  # 10 条
        # 第 3 页起持续 500（前 2 页成功）：客户端重试耗尽 → 整批失败带部分进度
        original_jobs = list(self.state.jobs)

        class _FailAfterTwoPages(_R3SxHandler):
            def do_GET(self):
                state = self.server.stub_state
                parsed = urllib.parse.urlparse(self.path)
                query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
                if parsed.path == "/job/list" and int(query.get("offset", 0)) >= 4:
                    with state.lock:
                        state.requests.append(("GET", parsed.path, dict(query), True))
                    return self._send(500, {"code": 500, "message": "服务内部错误（桩）"})
                return super().do_GET()

        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _FailAfterTwoPages)
        self.httpd.stub_state = self.state
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.state.jobs = original_jobs
        with self.assertRaises(SyncError) as ctx:
            self.make_adapter(page_limit=2).fetch_tasks()
        text = str(ctx.exception)
        self.assertIn("已完成 2 页", text)
        self.assertIn("获取 4 条", text)
        self.assertIn("不标记成功", text)

    def test_two_platform_rate_limit_isolated(self):
        """sxjob 限流重试状态不影响 hnwb 客户端（实例私有，无共享全局）。

        TP-API-002 修订：hnwb 客户端已对齐退避重试（默认 max_retries=3），
        本用例改为验证两平台客户端重试配置各自独立、互不串扰。"""
        from taskpilot.adapters.real_api_adapter import HnwbReadonlyClient
        self.state.arm("429", times=99)
        sx_client = SxjobReadonlyClient(self.base, TEST_KEY_SX, timeout=5,
                                        max_retries=1, backoff_base=0.01, backoff_cap=0.05)
        with self.assertRaises(SyncError):
            sx_client.job_list()
        hnwb_client = HnwbReadonlyClient("http://127.0.0.1:1", "demo-key", timeout=0.2)
        # 实例私有配置：sxjob 的 max_retries=1 不影响 hnwb 默认值（无共享状态）
        self.assertEqual(hnwb_client.max_retries, 3)
        self.assertEqual(sx_client.max_retries, 1)


class SxjobBaseUrlNormalizeTests(_R3SxBase):
    """H-015 修复专项：用户误把完整接口地址填进 API 服务地址时的防呆。

    根因复现（docs/test_logs/sxjob_AB复现_20261224.log）：base_url 含
    /job/list 时再拼一次 → /job/list/job/list → 平台 422/90006。
    修复后等价于成功客户端直接请求完整 URL 的效果。"""

    def test_client_strips_business_path(self):
        client = SxjobReadonlyClient(self.base + "/job/list", TEST_KEY_SX, timeout=5)
        self.assertEqual(client.base_url, self.base)

    def test_client_keeps_plain_base_unchanged(self):
        client = SxjobReadonlyClient(self.base + "/", TEST_KEY_SX, timeout=5)
        self.assertEqual(client.base_url, self.base)

    def test_adapter_strips_business_path(self):
        adapter = self.make_adapter(base_url=self.base + "/job/list")
        self.assertEqual(adapter.base_url, self.base)
        self.assertEqual(adapter.client.base_url, self.base)

    def test_full_url_config_still_fetches(self):
        """关键回归：配置填 https://.../job/list 也能正常分页拉取（不再 422）。"""
        self.state.jobs = [make_sxjob_job(i) for i in range(9301, 9306)]  # 5 条
        adapter = self.make_adapter(page_limit=2, base_url=self.base + "/job/list")
        records = adapter.fetch_tasks()
        self.assertEqual(len(records), 5)
        paths = [r[1] for r in self.state.requests]
        self.assertTrue(all(p == "/job/list" for p in paths), paths)

    def test_health_check_with_business_path_ok(self):
        self.state.jobs = [make_sxjob_job(9311)]
        client = SxjobReadonlyClient(self.base + "/job/list", TEST_KEY_SX, timeout=5)
        out = client.health_check()
        self.assertTrue(out["ok"], out["message"])

    def test_hnwb_platform_unaffected(self):
        """防呆只作用于 sxjob：hnwb 适配器不做路径剥离（行为零变化）。"""
        from taskpilot.adapters.real_api_adapter import HnwbReadonlyClient
        hnwb = HnwbReadonlyClient("http://127.0.0.1:1/task/list", "demo-key", timeout=0.2)
        self.assertEqual(hnwb.base_url, "http://127.0.0.1:1/task/list")


if __name__ == "__main__":
    unittest.main()