"""TP-API-002：hnwb 客户端退避重试 + 分页保护 + 断点续传契约 功能测试。

全部使用本地回环桩服务（虚构数据、虚构 Key），不触达任何真实平台。
测试口径镜像 TP-API-001-R3 sxjob 专项（tests/test_tp001r3.py L398-689），
验证 hnwb 侧已对齐同口径的：
- 429/5xx/超时 有上限指数退避重试（Retry-After 优先，超 cap 放弃）；
- AUTH（HTTP 401/403、业务码 90002）与 FORMAT（坏 JSON/非对象）不重试；
- 重试耗尽错误消息含尝试次数，且不含 API Key 明文；
- 分页保护：单页失败部分进度诊断、offset 回显校验、重复页检测、
  跨页重复 ID 去重、max_records 保护上限、空页终止；
- 断点续传契约：失败批次不入库不标记成功，恢复后重复同步由引擎去重。

注意：本文件所有数据均为虚构测试数据（任务书 §安全要求），
不代表真实 hnwb.net 平台行为；真实联调仍挂阻塞（见
docs/API契约与阻塞项清单_TP-API-002.md §4）。
"""
import json
import time
import unittest
import urllib.parse

from test_real_api_tp001r1 import (
    DEMO_NODE,
    TEST_KEY,
    RealApiStubBase,
    _StubHandler,
    _StubState,
    make_detail,
    make_job,
    make_task_record,
)

from taskpilot.adapters.real_api_adapter import HnwbReadonlyClient, RealApiAdapter
from taskpilot.services.sync_service import SyncError, SyncErrorKind, SyncService


# ---------------------------------------------------------------- 扩展桩

class _H002State(_StubState):
    """在 R1 桩状态上追加分页保护场景开关（均为桩侧行为，不影响生产代码）。"""

    def __init__(self):
        super().__init__()
        self.pages = None            # 分页覆盖：[[记录...], [记录...], ...]
        self.echo_bad = False        # 响应回显错误 offset（触发 offset 未前进）
        self.fail_after_pages = None  # 第 N 页起持续 500（部分进度诊断）


class _H002Handler(_StubHandler):
    """扩展 /wxb-task/list 行为：429+Retry-After 头、pages 分页覆盖、分页故障注入。

    其余路径（详情/群/职位）完全沿用 R1 基类 _StubHandler。"""

    def do_GET(self):
        state = self.server.stub_state
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/wxb-task/list":
            query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
            # 429 带 Retry-After 头（hang 槽位复用为 retry_after 秒数）
            with state.lock:
                if (state.fault and state.fault[0] == "429_ra" and state.fault[1] > 0):
                    state.fault[1] -= 1
                    ra = int(state.fault[2])
                    state.requests.append(("GET", parsed.path, dict(query), True))
                    body = json.dumps({"code": 429, "message": "限流（桩）"},
                                      ensure_ascii=False).encode("utf-8")
                    self.send_response(429)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Retry-After", str(ra))
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if state.pages is not None:
                    offset = int(query.get("offset", 0))
                    limit = int(query.get("limit", 20))
                    idx = offset // max(1, limit)
                    state.requests.append(("GET", parsed.path, dict(query), True))
                    if state.fail_after_pages is not None and idx >= state.fail_after_pages:
                        return self._send(500, {"code": 500, "message": "服务内部错误（桩·分页故障注入）"})
                    page = state.pages[idx] if idx < len(state.pages) else []
                    data = {"list": [dict(r) for r in page]}
                    if state.echo_bad:
                        data["offset"] = offset + 999  # 故意回显错误 offset
                    return self._send(200, {"code": 0, "data": data})
        return super().do_GET()


class _Hnwb002Base(RealApiStubBase):
    """R1 基座 + API-002 扩展桩（每用例独立服务实例）。"""

    def setUp(self):
        super().setUp()
        # serve_forever 按请求即时取 RequestHandlerClass，此处替换无竞态窗口
        self.httpd.stub_state = _H002State()
        self.state = self.httpd.stub_state
        self.httpd.RequestHandlerClass = _H002Handler

    def fast_client(self, **kw):
        kw.setdefault("max_retries", 3)
        kw.setdefault("backoff_base", 0.01)
        kw.setdefault("backoff_cap", 0.05)
        timeout = kw.pop("timeout", 5)
        return HnwbReadonlyClient(self.base, TEST_KEY, timeout=timeout, **kw)

    def make_adapter002(self, **kw):
        kw.setdefault("page_limit", 2)
        kw.setdefault("max_retries", 0)     # 分页用例聚焦保护逻辑，重试由客户端层覆盖
        kw.setdefault("detail_interval", 0)
        kw.setdefault("list_interval", 0)
        return RealApiAdapter(self.base, TEST_KEY, timeout=5, repo=self.repo, **kw)

    def seed_pages(self, id_groups, job_ids=("2286",)):
        """按分页 ID 组构造 pages 覆盖，并注册全部任务详情与职位桩。"""
        all_ids = [i for group in id_groups for i in group]
        self.state.pages = [[make_task_record(i) for i in group] for group in id_groups]
        self.seed_task_details(all_ids, job_ids=job_ids)


# ---------------------------------------------------------------- 客户端退避重试

class HnwbRetryTests(_Hnwb002Base):

    def test_default_params_present(self):
        """生产默认：max_retries=3、退避基/上限存在（TP-API-002 加固标记）。"""
        c = HnwbReadonlyClient(self.base, TEST_KEY)
        self.assertEqual(c.max_retries, 3)
        self.assertEqual(c.backoff_base, 0.5)
        self.assertEqual(c.backoff_cap, 8.0)

    def test_429_retry_then_success(self):
        self.state.arm("429", times=2)
        payload = self.fast_client().task_list(limit=2)
        self.assertEqual(payload["code"], 0)
        self.assertEqual(len(self.state.requests), 3)  # 2 次失败 + 1 次成功

    def test_429_retry_after_respected(self):
        """Retry-After=1 秒：实际等待不少于 0.8 秒（含网络抖动容差）。"""
        self.state.arm("429_ra", times=1, hang=1)
        t0 = time.monotonic()
        payload = self.fast_client(backoff_cap=2.0).task_list(limit=2)
        elapsed = time.monotonic() - t0
        self.assertEqual(payload["code"], 0)
        self.assertGreaterEqual(elapsed, 0.8)

    def test_429_retry_after_over_cap_gives_up(self):
        """Retry-After 远超退避上限：放弃重试并提示 Retry-After（不傻等）。"""
        self.state.arm("429_ra", times=99, hang=999)
        with self.assertRaises(SyncError) as ctx:
            self.fast_client().task_list(limit=2)
        self.assertEqual(ctx.exception.kind, SyncErrorKind.SERVER)
        self.assertIn("Retry-After", str(ctx.exception))
        self.assertIn("超过退避上限", str(ctx.exception))
        self.assertEqual(len(self.state.requests), 1)  # 未盲目重试

    def test_5xx_backoff_retry_then_success(self):
        self.state.arm("500", times=2)
        payload = self.fast_client().task_list(limit=2)
        self.assertEqual(payload["code"], 0)
        self.assertEqual(len(self.state.requests), 3)

    def test_timeout_retry_then_success(self):
        """首次请求服务端挂起→客户端超时→重试后成功（NETWORK 类可重试）。"""
        self.state.arm("500", times=1, hang=0.6)
        payload = self.fast_client(timeout=0.2).task_list(limit=2)
        self.assertEqual(payload["code"], 0)
        self.assertGreaterEqual(len(self.state.requests), 2)

    def test_retries_exhausted_raises_with_count(self):
        self.state.arm("500", times=99)
        with self.assertRaises(SyncError) as ctx:
            self.fast_client(max_retries=2).task_list(limit=2)
        self.assertIn("已重试 2 次", str(ctx.exception))
        self.assertEqual(len(self.state.requests), 3)  # 首次 + 2 次重试

    def test_auth_http_not_retried(self):
        self.state.arm("401", times=99)
        with self.assertRaises(SyncError) as ctx:
            self.fast_client().task_list(limit=2)
        self.assertEqual(ctx.exception.kind, SyncErrorKind.AUTH)
        self.assertEqual(len(self.state.requests), 1)

    def test_business_auth_not_retried(self):
        self.state.arm("90002", times=99)
        with self.assertRaises(SyncError) as ctx:
            self.fast_client().task_list(limit=2)
        self.assertEqual(ctx.exception.kind, SyncErrorKind.AUTH)
        self.assertEqual(len(self.state.requests), 1)

    def test_format_not_retried(self):
        for kind in ("badjson", "notdict"):
            with self.subTest(kind=kind):
                self.state.arm(kind, times=99)
                with self.assertRaises(SyncError) as ctx:
                    self.fast_client().task_list(limit=2)
                self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertEqual(len([r for r in self.state.requests
                              if r[1] == "/wxb-task/list"]), 2)  # 各一次，无重试放大

    def test_unknown_business_code_is_server_not_auth(self):
        self.state.arm("biz", times=99)
        with self.assertRaises(SyncError) as ctx:
            self.fast_client(max_retries=0).task_list(limit=2)
        self.assertEqual(ctx.exception.kind, SyncErrorKind.SERVER)
        self.assertIn("平台业务错误", str(ctx.exception))

    def test_no_key_leak_in_retry_errors(self):
        self.state.arm("500", times=99)
        with self.assertRaises(SyncError) as ctx:
            self.fast_client(max_retries=1).task_list(limit=2)
        self.assertNotIn(TEST_KEY, str(ctx.exception))

    def test_retry_state_isolated_between_instances(self):
        """实例私有重试配置：一个客户端耗尽不影响另一个全新实例。"""
        self.state.arm("500", times=99)
        with self.assertRaises(SyncError):
            self.fast_client(max_retries=1).task_list(limit=2)
        self.state.arm("500", times=0)  # 撤除故障
        payload = HnwbReadonlyClient(self.base, TEST_KEY, timeout=5, max_retries=0).task_list(limit=2)
        self.assertEqual(payload["code"], 0)


# ---------------------------------------------------------------- 分页保护

class HnwbPaginationGuardTests(_Hnwb002Base):

    def test_normal_multi_page(self):
        self.seed_pages([["H2-A", "H2-B"], ["H2-C"]])
        records = self.make_adapter002().fetch_tasks()
        ids = sorted(str(r.get("external_task_id") or "") for r in records)
        self.assertEqual(ids, ["H2-A", "H2-B", "H2-C"])

    def test_empty_page_terminates(self):
        self.seed_pages([["H2-A", "H2-B"]])  # 恰好整页后接空页
        records = self.make_adapter002().fetch_tasks()
        self.assertEqual(len(records), 2)

    def test_offset_echo_mismatch_fails(self):
        self.seed_pages([["H2-A", "H2-B"], ["H2-C"]])
        self.state.echo_bad = True
        with self.assertRaises(SyncError) as ctx:
            self.make_adapter002().fetch_tasks()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertIn("offset 未前进", str(ctx.exception))

    def test_repeat_page_detected(self):
        self.seed_pages([["H2-A", "H2-B"], ["H2-A", "H2-B"], ["H2-A", "H2-B"]])
        with self.assertRaises(SyncError) as ctx:
            self.make_adapter002().fetch_tasks()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertIn("重复页", str(ctx.exception))
        self.assertIn("不标记成功", str(ctx.exception))

    def test_duplicate_ids_deduped(self):
        self.seed_pages([["H2-A", "H2-B"], ["H2-C", "H2-A"], ["H2-D"]])
        records = self.make_adapter002().fetch_tasks()
        ids = sorted(str(r.get("external_task_id") or "") for r in records)
        self.assertEqual(ids, ["H2-A", "H2-B", "H2-C", "H2-D"])  # H2-A 跨页重复仅保留一条

    def test_max_records_protection(self):
        self.seed_pages([["H2-A", "H2-B"], ["H2-C", "H2-D"]])
        with self.assertRaises(SyncError) as ctx:
            self.make_adapter002(max_records=2).fetch_tasks()
        self.assertEqual(ctx.exception.kind, SyncErrorKind.FORMAT)
        self.assertIn("保护上限 2", str(ctx.exception))

    def test_mid_page_failure_partial_diagnostic(self):
        """第 3 页起持续故障（客户端重试耗尽后）→ 报错附部分进度诊断，绝不返回部分列表。"""
        self.seed_pages([["H2-A", "H2-B"], ["H2-C", "H2-D"], ["H2-E", "H2-F"]])
        self.state.fail_after_pages = 2
        with self.assertRaises(SyncError) as ctx:
            self.make_adapter002().fetch_tasks()
        msg = str(ctx.exception)
        self.assertIn("已完成 2 页", msg)
        self.assertIn("获取 4 条", msg)
        self.assertIn("offset=4", msg)
        self.assertIn("不标记成功", msg)

    def test_no_key_leak_in_pagination_errors(self):
        self.seed_pages([["H2-A", "H2-B"]])
        self.state.echo_bad = True
        with self.assertRaises(SyncError) as ctx:
            self.make_adapter002().fetch_tasks()
        self.assertNotIn(TEST_KEY, str(ctx.exception))


# ---------------------------------------------------------------- 断点续传契约

class HnwbSyncContractTests(_Hnwb002Base):

    def _sync(self, adapter=None):
        return SyncService(self.repo, adapter=adapter or self.make_adapter002(max_retries=0),
                           node_service=self.node, api_config=self.api_config)

    def test_incremental_disabled_contract(self):
        """supports_incremental=False：增量规则未真实验证，不推进游标（契约声明）。"""
        self.assertFalse(RealApiAdapter.supports_incremental)

    def test_failed_batch_not_marked_success_then_retry_safe(self):
        """失败批次：不入库、记录失败原因、已有任务不破坏；恢复后重同步去重安全。"""
        self.state.tasks = [make_task_record("H2-S1"), make_task_record("H2-S2")]
        self.seed_task_details(["H2-S1", "H2-S2"])
        adapter = self.make_adapter002(max_retries=0)
        sync = self._sync(adapter)
        ok = sync.sync_now()
        self.assertEqual(ok["inserted"], 2)
        self.assertEqual(len(self.repo.list_all()), 2)

        self.state.arm("500", times=99)  # 持续故障（max_retries=0 立即耗尽）
        bad = self._sync(self.make_adapter002(max_retries=0)).sync_now()
        self.assertEqual(bad["failed"], 1)
        self.assertEqual(bad["inserted"], 0)
        self.assertEqual(bad["errors"][0]["kind"], "server")
        self.assertIn("已重试 0 次", bad["errors"][0]["reason"])
        # 失败不破坏已有任务、不标记成功
        self.assertEqual(len(self.repo.list_all()), 2)
        self.assertIsNotNone(self.repo.find_external("H2-S1"))
        config = self.api_config.get_config()
        self.assertIn("500", config.get("last_sync_error", ""))

        self.state.arm("500", times=0)  # 故障撤除 → 重同步（引擎去重保证安全重试）
        retry = self._sync(self.make_adapter002(max_retries=0)).sync_now()
        self.assertEqual(retry["failed"], 0)
        self.assertEqual(retry["inserted"], 0)  # 全部命中去重，无重复入库
        self.assertEqual(len(self.repo.list_all()), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
