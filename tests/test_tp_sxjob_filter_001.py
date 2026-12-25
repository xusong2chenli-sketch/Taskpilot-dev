"""TP-SXJOB-FILTER-001 专项 L1 测试：职位筛选与测试拉取（环节一）。

真实性边界（与 tests/test_real_api_tp001r2.py 同口径）：
- 全部使用本地桩 HTTP 服务（127.0.0.1 随机端口），**不是真实平台验证**；
  真实只读取证记录另见交付文档。
- 桩按已取证真实形态构造（code=200、data.list/total/limit/offset、
  无权 HTTP 422＋code=90006）；额外支持"服务端参数拒绝"故障注入，
  用于验证降级回落路径。
- 全部职位/Key 为虚构演示数据（TEST_KEY_SX），绝不使用真实凭据。
- 桩只实现 GET；非 GET 一律 405。

覆盖（获批方案 §6 测试计划）：
1) 配置默认值/校验/条件摘要；2) 服务端参数白名单构造与透传；
3) 分页拉取/本地过滤/企业去重/黑名单/截断；4) 服务端参数失败降级、
鉴权失败不降级、分页中断、取消、结构非法；5) **零副作用铁律**
（tasks/app_settings/send_logs 等逐行不变、请求全 GET、模块无入库引用）；
6) 弹窗 UI 冒烟（offscreen）：状态机渲染、保存≠导入、未配置拦截。
"""
import json
import os
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from taskpilot.adapters.sxjob_api_adapter import (
    SXJOB_QUERY_WHITELIST, SxjobReadonlyClient, strip_personal_fields)
from taskpilot.database import Database
from taskpilot.repository import TaskRepository
from taskpilot.models import Task
from taskpilot.services.api_config_service import (
    ApiConfigService, PLATFORM_SXJOB)
from taskpilot.services.job_filter_service import (
    FILTER_CONFIG_KEY, FilterResult, JobFilterService, build_server_params,
    config_hash, default_filter_config, normalize_config, split_keywords,
    validate_config)
from taskpilot.services.node_service import NodeService
from taskpilot.services.sync_service import SyncError, SyncErrorKind

try:  # 复用 R2 脚手架（命名空间包，两种运行方式兼容）
    from tests.test_real_api_tp001r2 import TEST_KEY_SX, DEMO_NODE, make_sxjob_job
except ImportError:  # pragma: no cover
    from test_real_api_tp001r2 import TEST_KEY_SX, DEMO_NODE, make_sxjob_job

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
os.environ.setdefault("no_proxy", "127.0.0.1,localhost")

_NO_FAULT = object()


def make_ft_job(job_id, company=None, **overrides):
    """筛选测试职位（虚构）：带 company_id/welfare/views 等本地过滤字段。"""
    data = {"id": job_id, "title": f"测试职位{job_id}",
            "company_name": company or f"演示企业{job_id % 5}（虚构）",
            "company_id": job_id % 5,
            "salary_display": "6000-8000元/月",
            "salary_low": "6000.00", "salary_high": "8000.00",
            "address": "合肥市（虚构）", "content": f"描述{job_id}",
            "job_detail_url": f"https://www.sxjob.net/s/f{job_id}",
            "is_validated": 1, "category_id": job_id % 3,
            "welfare": ",29,25,", "work_type_value": "全职",
            "views": 100 + job_id, "applies": job_id % 7,
            "created_at": "2026-12-01T02:00:00Z",
            "updated_at": "2026-12-01T02:00:00Z"}
    data.update(overrides)
    return data


# ------------------------------------------------------------------ 桩服务

class _FtState:
    def __init__(self, jobs=None):
        self.jobs = list(jobs or [])
        self.requests = []          # (method, path, query, has_key)
        self.fault = None           # [kind, remaining]
        self.reject_filters = False # 带白名单扩展参数 → 业务错误（触发降级）
        self.lock = threading.Lock()

    def arm(self, kind, times=1):
        with self.lock:
            self.fault = [kind, times]


class _FtHandler(BaseHTTPRequestHandler):
    server_version = "SxjobFilterStub/1.0"

    def log_message(self, *args):
        pass

    def _send(self, status, body=None, raw=None):
        data = raw if raw is not None else json.dumps(
            body or {}, ensure_ascii=False).encode("utf-8")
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
            kind = fault[0]
            if kind == "422_90006":
                return self._send(422, {"code": 90006, "message": "该密钥无权访问此接口"})
            if kind == "500":
                return self._send(500, {"code": 500, "message": "服务错误（桩）"})
            if kind == "badjson":
                return self._send(200, raw=b"{oops")
            if kind == "nolist":
                return self._send(200, {"code": 200,
                                        "data": {"limit": 20, "offset": 0, "total": 0}})
        if parsed.path != "/job/list":
            return self._send(404, {"code": 404, "message": "未知路径（桩）"})
        if not has_key:
            return self._send(422, {"code": 90006, "message": "该密钥无权访问此接口"})
        extra = set(query) - {"limit", "offset", "order"}
        if extra and state.reject_filters:
            # 模拟平台拒绝未支持参数 → SERVER 类业务错误 → 服务应降级本地筛选
            return self._send(200, {"code": 40001, "message": "非法参数（桩）"})
        limit = int(query.get("limit", 20))
        offset = int(query.get("offset", 0))
        items = list(state.jobs)
        if "keyword" in query:  # 桩语义：平台宽匹配（标题/描述包含）
            kw = query["keyword"]
            items = [j for j in items
                     if kw in str(j.get("title", "")) or kw in str(j.get("content", ""))]
        for pk in ("category_id", "company_id", "is_validated"):
            if pk in query:
                items = [j for j in items if str(j.get(pk)) == query[pk]]
        page = items[offset:offset + limit]
        return self._send(200, {"code": 200,
                                "data": {"limit": limit, "offset": offset,
                                         "total": len(items), "list": page}})

    def _reject_write(self):
        state = self.server.stub_state
        with state.lock:
            state.requests.append((self.command, urllib.parse.urlparse(self.path).path,
                                   {}, False))
        self._send(405, {"code": 405, "message": "只读桩：写入被拒绝"})

    do_POST = _reject_write
    do_PUT = _reject_write
    do_DELETE = _reject_write
    do_PATCH = _reject_write


class _FtBase(unittest.TestCase):
    """每用例独立桩（随机端口）＋独立临时库。"""

    jobs = []

    def setUp(self):
        self.state = _FtState(self.jobs)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _FtHandler)
        self.httpd.stub_state = self.state
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.client = SxjobReadonlyClient(self.base, TEST_KEY_SX,
                                          timeout=5, max_retries=0)
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "tp_filter.db")
        self.repo = TaskRepository(self.db)
        self.node = NodeService(self.db)
        self.node.configure(DEMO_NODE)
        self.api_config_sx = ApiConfigService(self.repo, PLATFORM_SXJOB)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    def service(self, cfg=None, page_limit=20, interval=0.0):
        return JobFilterService(self.client, cfg or default_filter_config(),
                                page_limit=page_limit, request_interval=interval)


class _SeqClient:
    """脚本化假客户端：按页返回预制载荷/按需抛错（UI 无关的边界路径）。"""

    def __init__(self, pages, errors=None):
        self.pages = pages          # list[payload dict]
        self.errors = errors or {}  # call_index -> SyncError（第 N 次调用抛错）
        self.calls = []

    def job_list(self, limit=20, offset=0, order=None, filters=None):
        idx = len(self.calls)
        self.calls.append({"limit": limit, "offset": offset,
                           "order": order, "filters": dict(filters or {})})
        if idx in self.errors:
            raise self.errors[idx]
        if idx < len(self.pages):
            return self.pages[idx]
        return {"code": 200, "data": {"limit": limit, "offset": offset,
                                      "total": 0, "list": []}}


def payload(jobs, limit=20, offset=0, total=None, echoed_offset=None):
    return {"code": 200, "data": {
        "limit": limit,
        "offset": offset if echoed_offset is None else echoed_offset,
        "total": len(jobs) if total is None else total, "list": list(jobs)}}


# ------------------------------------------------------------------ 纯函数

class TestConfigHelpers(unittest.TestCase):

    def test_defaults(self):
        cfg = default_filter_config()
        self.assertEqual(cfg["max_count"], 500)
        self.assertTrue(cfg["dedup_companies"])
        self.assertFalse(cfg["blacklist_enabled"])
        self.assertFalse(cfg["use_server_keyword"])

    def test_normalize_ignores_unknown_keys(self):
        cfg = normalize_config({"keywords": "a", "evil_key": "x",
                                "max_count": 99999, "dedup_companies": "0"})
        self.assertNotIn("evil_key", cfg)
        self.assertEqual(cfg["max_count"], 2000)  # 钳制上限

    def test_split_keywords(self):
        self.assertEqual(split_keywords("a，b,,a, c "), ["a", "b", "c"])

    def test_validate_errors(self):
        cfg = default_filter_config()
        self.assertEqual(validate_config(cfg), [])
        cfg["keywords"] = ",".join(f"k{i}" for i in range(16))
        self.assertTrue(any("15" in e for e in validate_config(cfg)))
        cfg = default_filter_config()
        cfg["salary_low"], cfg["salary_high"] = "8000", "3000"
        self.assertTrue(any("下限" in e for e in validate_config(cfg)))
        cfg = default_filter_config()
        cfg["created_start"], cfg["created_end"] = "2026-12-10", "2026-12-01"
        self.assertTrue(any("晚于" in e for e in validate_config(cfg)))
        cfg = default_filter_config()
        cfg["use_server_keyword"] = True
        cfg["keywords"] = "a,b"
        self.assertTrue(any("单个" in e for e in validate_config(cfg)))

    def test_config_hash(self):
        a, b = default_filter_config(), default_filter_config()
        self.assertEqual(config_hash(a), config_hash(b))
        b["keywords"] = "x"
        self.assertNotEqual(config_hash(a), config_hash(b))
        self.assertEqual(len(config_hash(a)), 8)

    def test_build_server_params_whitelist(self):
        cfg = default_filter_config()
        cfg.update({"category_id": "7", "company_id": "", "views_min": "50",
                    "company_keyword": "某司", "welfare_id": "29"})
        params = build_server_params(cfg)
        self.assertEqual(params.get("category_id"), 7)
        self.assertNotIn("views_min", params)       # 本地参数绝不上行
        self.assertNotIn("company_keyword", params)
        self.assertNotIn("welfare_id", params)
        self.assertTrue(set(params) <= SXJOB_QUERY_WHITELIST)

    def test_build_server_params_keyword_gating(self):
        cfg = default_filter_config()
        cfg["keywords"] = "会计"
        self.assertNotIn("keyword", build_server_params(cfg))  # 未开预筛不上行
        cfg["use_server_keyword"] = True
        self.assertEqual(build_server_params(cfg).get("keyword"), "会计")

    def test_keep_keys_new_fields(self):
        raw = make_ft_job(1, contact_mobile="13800000000", ip="1.2.3.4")
        cleaned = strip_personal_fields(raw)
        for k in ("company_id", "welfare", "views", "applies", "work_type_value"):
            self.assertIn(k, cleaned)
        for k in ("contact_mobile", "ip"):
            self.assertNotIn(k, cleaned)


# ------------------------------------------------------------------ 服务：真实只读（桩）

class TestTestPullRealStub(_FtBase):

    def setUp(self):
        self.jobs = [make_ft_job(i) for i in range(1, 46)]  # 45 条 / page20 → 3 页
        super().setUp()

    def test_basic_pagination_success(self):
        res = self.service().test_pull()
        self.assertTrue(res.ok, res.error_message)
        self.assertEqual(res.pages_fetched, 3)
        self.assertEqual(res.server_total, 45)
        self.assertFalse(res.degraded)
        self.assertFalse(res.canceled)
        # 企业去重：company_id 1..5 循环 → 仅 5 家企业
        self.assertEqual(len(res.items), 5)
        self.assertEqual(res.dedup_removed, 40)
        self.assertEqual(res.hit_before_dedup, 45)

    def test_no_dedup_keeps_all(self):
        cfg = default_filter_config()
        cfg["dedup_companies"] = False
        res = self.service(cfg).test_pull()
        self.assertTrue(res.ok)
        self.assertEqual(len(res.items), 45)

    def test_max_count_truncation(self):
        cfg = default_filter_config()
        cfg.update({"dedup_companies": False, "max_count": 30})
        res = self.service(cfg).test_pull()
        self.assertTrue(res.ok)
        self.assertEqual(len(res.items), 30)
        self.assertTrue(res.stopped_by_limit)
        self.assertEqual(res.truncated, -1)  # 未探尽如实标注
        self.assertEqual(res.pages_fetched, 2)  # 第 2 页达到上限即停

    def test_local_filters_salary_welfare_views_keyword(self):
        cfg = default_filter_config()
        cfg.update({"salary_low": "7000", "welfare_id": "29",
                    "views_min": "100", "dedup_companies": False})
        res = self.service(cfg).test_pull()
        self.assertTrue(res.ok)
        self.assertEqual(len(res.items), 45)  # 6000-8000 与 7000 区间相交

        cfg2 = default_filter_config()
        cfg2.update({"welfare_id": "777", "dedup_companies": False})
        self.assertEqual(self.service(cfg2).test_pull().items, [])

        cfg3 = default_filter_config()
        cfg3.update({"keywords": "职位2,", "dedup_companies": False})
        res3 = self.service(cfg3).test_pull()
        self.assertTrue(all("职位2" in (str(i.get("title")) + str(i.get("company_name")))
                            for i in res3.items))
        self.assertGreater(len(res3.items), 0)

    def test_missing_salary_excluded(self):
        self.state.jobs = [make_ft_job(91, salary_low="", salary_high="",
                                       company_id=91,
                                       company_name="面议公司（虚构）")]
        cfg = default_filter_config()
        cfg["salary_low"] = "5000"
        res = self.service(cfg).test_pull()
        self.assertTrue(res.ok)
        self.assertEqual(res.items, [])  # 面议字段缺失不命中薪资条件

    def test_blacklist(self):
        cfg = default_filter_config()
        cfg.update({"blacklist_enabled": True, "blacklist_keywords": "演示企业1",
                    "dedup_companies": False})
        res = self.service(cfg).test_pull()
        self.assertTrue(res.ok)
        self.assertEqual(res.blacklist_removed, 9)  # id%5==1 → 9 条
        self.assertTrue(all("演示企业1（虚构）" != i.get("company_name")
                            for i in res.items))

    def test_server_param_degrade_to_local(self):
        self.state.reject_filters = True
        cfg = default_filter_config()
        cfg.update({"category_id": "1", "dedup_companies": False})
        res = self.service(cfg).test_pull()
        self.assertTrue(res.ok, res.error_message)
        self.assertTrue(res.degraded)
        self.assertIn("40001", res.degraded_reason)
        self.assertTrue(res.items)
        self.assertTrue(all(str(i.get("category_id")) == "1" for i in res.items))
        # 降级后不再携带服务端筛选参数
        last_q = self.state.requests[-1][2]
        self.assertEqual(set(last_q) - {"limit", "offset", "order"}, set())

    def test_auth_error_no_degrade(self):
        self.state.arm("422_90006")
        res = self.service().test_pull()
        self.assertFalse(res.ok)
        self.assertEqual(getattr(res.error_kind, "value", res.error_kind), "auth")
        self.assertFalse(res.degraded)  # 鉴权失败绝不回落掩盖

    def test_first_page_structure_error(self):
        self.state.arm("nolist")
        res = self.service().test_pull()
        self.assertFalse(res.ok)
        self.assertEqual(getattr(res.error_kind, "value", res.error_kind), "format")

    def test_zero_side_effects(self):
        # 基线数据 + 设置快照（migrations 会预播 sxjob_filter_config 种子键，
        # 故按"逐行不变"断言，而非该键不存在）
        self.repo.create(Task(title="基线任务", wxid="wxid_baseline",
                              group_name="测试群1", message="m", scheduled_at="",
                              status="paused", source="manual",
                              external_task_id=None))
        self.repo.set_setting("unrelated_key", "keep-me")
        snap = self._snapshot()
        cfg = default_filter_config()
        cfg["keywords"] = "测试职位"
        res = self.service(cfg).test_pull()
        self.assertTrue(res.ok)
        self.assertEqual(self._snapshot(), snap)  # 全部表逐行不变
        methods = {m for m, *_ in self.state.requests}
        self.assertEqual(methods, {"GET"})  # 全只读

    def _snapshot(self):
        with self.db.transaction() as c:
            return {
                "tasks": [tuple(r) for r in c.execute(
                    "SELECT * FROM tasks ORDER BY id")],
                "settings": [tuple(r) for r in c.execute(
                    "SELECT * FROM app_settings ORDER BY key")],
                "send_logs": [tuple(r) for r in c.execute(
                    "SELECT * FROM send_logs ORDER BY id")],
                "executions": [tuple(r) for r in c.execute(
                    "SELECT * FROM send_executions ORDER BY id")],
                "notifications": [tuple(r) for r in c.execute(
                    "SELECT * FROM notifications ORDER BY id")],
            }


class TestJobListWhitelistPassthrough(_FtBase):

    def test_filters_whitelist_and_ignore(self):
        self.client.job_list(limit=5, offset=0, order="-id",
                             filters={"keyword": "会计", "category_id": 7,
                                      "evil_param": "x", "empty": ""})
        q = self.state.requests[-1][2]
        self.assertEqual(q.get("keyword"), "会计")
        self.assertEqual(q.get("category_id"), "7")
        self.assertNotIn("evil_param", q)   # 非白名单绝不进 query
        self.assertNotIn("empty", q)
        self.assertNotIn("evil", self.base + urllib.parse.urlencode(q))

    def test_default_signature_unchanged(self):
        self.client.job_list()
        self.assertEqual(set(self.state.requests[-1][2]), {"limit", "offset"})


# ------------------------------------------------------------------ 服务：边界路径（假客户端）

class TestEdgePaths(unittest.TestCase):

    def _run(self, seq_client, cfg=None):
        svc = JobFilterService(seq_client, cfg or default_filter_config(),
                               page_limit=20, request_interval=0)
        return svc.test_pull()

    def test_mid_page_failure_not_disguised(self):
        jobs = [make_ft_job(i) for i in range(1, 21)]
        cli = _SeqClient([payload(jobs, total=40)],
                         errors={1: SyncError(SyncErrorKind.SERVER, "第2页断流（桩）")})
        res = self._run(cli)
        self.assertFalse(res.ok)
        self.assertIn("断流", res.error_message)
        self.assertEqual(res.pages_fetched, 1)

    def test_cancel_midway(self):
        p1 = [make_ft_job(i) for i in range(1, 21)]
        p2 = [make_ft_job(i) for i in range(21, 41)]
        cli = _SeqClient([payload(p1, total=40), payload(p2, offset=20, total=40)])
        svc = JobFilterService(cli, default_filter_config(),
                               page_limit=20, request_interval=0)
        res = svc.test_pull(cancel_cb=lambda: True)
        self.assertTrue(res.canceled)
        self.assertFalse(res.ok)          # 取消绝不伪装成功
        self.assertEqual(res.pages_fetched, 1)
        self.assertIn("已取消", res.summary_line())

    def test_offset_echo_mismatch(self):
        cli = _SeqClient([payload([make_ft_job(1)], echoed_offset=999)])
        res = self._run(cli)
        self.assertFalse(res.ok)
        self.assertEqual(getattr(res.error_kind, "value", str(res.error_kind)), "format")
        self.assertIn("offset", res.error_message)

    def test_max_pages_protection(self):
        # 每页都满且无 total 收敛 → 必须由 MAX_PAGES 终止（不死循环）
        never = [make_ft_job(i, welfare="") for i in range(1, 21)]
        big = {"code": 200, "data": {"limit": 20, "offset": None,
                                     "total": None, "list": never}}

        class _Endless(_SeqClient):
            def __init__(self):
                super().__init__([])

            def job_list(self, **kw):
                self.calls.append(kw)
                d = json.loads(json.dumps(big))
                d["data"]["offset"] = kw.get("offset", 0)
                return d

        cfg = default_filter_config()
        cfg.update({"welfare_id": "888", "dedup_companies": False})
        res = self._run(_Endless(), cfg)
        self.assertTrue(res.ok)
        self.assertLessEqual(res.pages_fetched, 1000)  # MAX_PAGES 铁顶
        self.assertEqual(res.items, [])

    def test_progress_callback(self):
        p1 = [make_ft_job(i) for i in range(1, 21)]
        p2 = [make_ft_job(i) for i in range(21, 41)]
        cli = _SeqClient([payload(p1, total=40), payload(p2, offset=20, total=40)], )
        seen = []
        svc = JobFilterService(cli, {**default_filter_config(),
                                     "dedup_companies": False},
                               page_limit=20, request_interval=0)
        res = svc.test_pull(progress_cb=lambda p, f, s: seen.append((p, f, s)))
        self.assertTrue(res.ok)
        self.assertEqual(seen[0][0], 1)  # 第一页完成后回调进度

    def test_module_isolation_evidence(self):
        """零副作用静态证据：服务模块 import 层面无任何入库/发送/引擎引用。"""
        import ast
        from taskpilot.services import job_filter_service as m
        tree = ast.parse(Path(m.__file__).read_text(encoding="utf-8"))
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports += [(a.name, None) for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                imports += [(node.module or "", a.name) for a in node.names]
        forbidden_modules = ("repository", "sender", "scheduler", "notify",
                             "eventbus", "wx", "workers")
        for mod, _ in imports:
            low = (mod or "").lower()
            self.assertFalse(any(f in low for f in forbidden_modules),
                             f"筛选服务不应导入 {mod}")
        # 来自 sync_service 的引用仅允许错误类型定义（无引擎副作用）
        for mod, name in imports:
            if mod and mod.endswith("sync_service"):
                self.assertIn(name, ("SyncError", "SyncErrorKind"))
        # 无任何写库调用
        src_calls = {n.func.attr for n in ast.walk(tree)
                     if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
        for w in ("create", "save", "set_setting", "insert", "commit",
                  "record_sync_result"):
            self.assertNotIn(w, src_calls)


# ------------------------------------------------------------------ UI 冒烟（offscreen）

def _qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@unittest.skipUnless(os.environ.get("QT_TEST_UI") == "1",
                     "GUI 用例经 QT_TEST_UI=1 启用（offscreen 运行）")
class TestJobFilterDialogUI(_FtBase):

    def setUp(self):
        self.jobs = [make_ft_job(i) for i in range(1, 6)]
        super().setUp()
        _qapp()

    class _FakeWin:
        def __init__(self, repo, api_cfg, accept_query=False):
            self.repo = repo
            self.api_configs = {PLATFORM_SXJOB: api_cfg}
            self.accepted = accept_query
            self.submitted = []

        def submit_platform_query(self, fn, handler):
            self.submitted.append((fn, handler))
            return self.accepted

    def _dialog(self):
        from taskpilot.ui.dialogs.job_filter_dialog import JobFilterDialog
        win = self._FakeWin(self.repo, self.api_config_sx)
        return JobFilterDialog(win, None), win

    def test_initial_empty_state(self):
        dlg, _ = self._dialog()
        self.assertIn("尚未拉取", dlg.stat_label.text())
        self.assertFalse(dlg.cancel_btn.isEnabled())
        self.assertEqual(dlg.table.rowCount(), 0)
        # 无导入/发送入口（环节一边界）
        texts = [dlg.save_btn.text(), dlg.pull_btn.text()]
        self.assertTrue(all("导入" not in t and "发送" not in t for t in texts))

    def test_render_success_and_missing_url(self):
        dlg, _ = self._dialog()
        res = FilterResult(ok=True, items=[
            {"company_name": "甲公司", "title": "职位A", "salary_display": "6k",
             "address": "合肥", "created_at": "2026-12-20T02:00:00Z",
             "is_validated": 1},  # 无 job_detail_url → 缺失（不按 ID 拼接）
        ], hit_before_dedup=1, pages_fetched=1, fetched_raw=1,
            server_total=1, elapsed_s=0.5, config_hash="abcd1234",
            stopped_by_limit=True)
        dlg._render(res)
        self.assertEqual(dlg.table.rowCount(), 1)
        self.assertIn("缺失", dlg.table.item(0, 6).text())
        self.assertNotIn("sxjob.net/job/", dlg.table.item(0, 6).text())
        self.assertIn("数量上限", dlg.stat_label.text())

    def test_render_error_and_canceled_states(self):
        dlg, _ = self._dialog()
        dlg._show_state("error", "鉴权失败（auth）")
        self.assertIn("拉取失败", dlg.stat_label.text())
        dlg._show_state("canceled", "完成 1 页")
        self.assertIn("不伪装成功", dlg.stat_label.text())

    def test_save_config_writes_json_and_warns_not_import(self):
        from unittest.mock import patch
        dlg, _ = self._dialog()
        dlg.keywords.setText("会计, 文员")
        dlg.max_count.setValue(120)
        with patch("taskpilot.ui.dialogs.job_filter_dialog.QMessageBox") as box:
            dlg.save_config()
        saved = json.loads(self.repo.get_setting(FILTER_CONFIG_KEY))
        self.assertEqual(saved["keywords"], "会计, 文员")
        self.assertEqual(saved["max_count"], 120)
        self.assertTrue(box.information.called)
        self.assertIn("≠ 导入", box.information.call_args[0][2])
        # 保存条件不产生任何任务
        with self.db.transaction() as c:
            self.assertEqual(c.execute(
                "SELECT COUNT(*) FROM tasks").fetchone()[0], 0)

    def test_save_invalid_config_blocked(self):
        from unittest.mock import patch
        dlg, _ = self._dialog()
        before = self.repo.get_setting(FILTER_CONFIG_KEY)  # 迁移种子键已存在
        dlg.keywords.setText(",".join(f"k{i}" for i in range(16)))
        with patch("taskpilot.ui.dialogs.job_filter_dialog.QMessageBox") as box:
            dlg.save_config()
        self.assertTrue(box.warning.called)
        self.assertEqual(self.repo.get_setting(FILTER_CONFIG_KEY), before)

    def test_start_pull_requires_stored_key(self):
        from unittest.mock import patch
        dlg, win = self._dialog()   # api_config 未保存 Key
        with patch("taskpilot.ui.dialogs.job_filter_dialog.QMessageBox") as box:
            dlg.start_pull()
        self.assertTrue(box.warning.called)
        self.assertEqual(win.submitted, [])      # 未提交后台查询
        self.assertFalse(dlg._running)

    def test_start_pull_uses_single_flight_channel(self):
        dlg, win = self._dialog()
        self.api_config_sx.save_config(self.base, TEST_KEY_SX)
        # 通道忙（accept=False）→ 弹窗不进入运行态
        dlg.start_pull()
        self.assertEqual(len(win.submitted), 1)
        self.assertFalse(dlg._running)
        # 通道接受 → 运行态：拉取期间表单禁用、取消可用
        win.accepted = True
        dlg.start_pull()
        self.assertTrue(dlg._running)
        self.assertFalse(dlg.pull_btn.isEnabled())
        self.assertTrue(dlg.cancel_btn.isEnabled())
        fn, handler = win.submitted[-1]
        # 直接执行后台函数验证结果装箱结构，再回调收尾
        result = fn()
        self.assertIn("filter_result", result)
        self.assertIsInstance(result["filter_result"], FilterResult)
        dlg._running = True
        handler(result)
        self.assertFalse(dlg._running)
        self.assertTrue(dlg.pull_btn.isEnabled())

    def test_no_key_leak_in_widgets(self):
        dlg, _ = self._dialog()
        self.api_config_sx.save_config(self.base, TEST_KEY_SX)
        for line in (dlg.stat_label.text(), dlg.hint_label.text()):
            self.assertNotIn(TEST_KEY_SX, line)


if __name__ == "__main__":
    unittest.main(verbosity=2)
