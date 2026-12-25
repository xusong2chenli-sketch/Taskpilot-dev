"""sxjob.net 平台只读适配器（TP-API-001-R2，0.1.8-R2）。

接口依据（第一阶段真实取证，2026-12-22）：
- OpenAPI 文档 GET /openapi/openapi.json（需 Key）；
- **唯一有证据的业务接口：GET /job/list（职位列表）**。
  成功响应 {"code":200,"data":{"limit","offset","order":["-id"],"total","list":[职位]}}；
  无权访问 HTTP 422＋{"code":90006,"message":"该密钥无权访问此接口"}；
  total 驱动分页已真实验证（offset=1142&limit=1 返回最后一条 id=3）。
- 证据文件：docs/evidence_TP-API-001-R2/sxjob_02/03/04；
  字段映射：docs/接口取证与字段映射报告_TP-API-001-R2第一阶段.md。

边界（必须遵守）：
- sxjob 是**职位平台**，不是任务平台：本适配器只接入职位列表，
  绝不虚构任务/详情/群接口（任务书明令 sxjob 仅接入职位列表）。
- 职位 → 统一任务对象：platform="sxjob"、external_task_id=str(职位id)；
  消息由 JobMessageBuilder 用真实字段生成；详情链接用平台返回的真实短链
  job_detail_url（缺短链明确报错，绝不凭空拼接）。
- 平台无目标群与计划发送时间 → group_name/scheduled_at 留空＋
  force_paused_reason 待人工配置（paused 入库，绝不进入调度）。
- wxid 归属本机已配置节点（**假设声明**：sxjob 职位无节点归属字段，
  导入后仍需引擎单节点精确匹配校验；未配置节点时留空由引擎拒绝）。
- 联系人/手机号/IP 等个人敏感字段一律剔除，凭据类字段递归脱敏。
- 只读 GET；X-Api-Key 请求头（绝不进 URL/日志/异常）。
"""
import json
import logging
import random
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from ..models import ExternalTask
from ..security_utils import sanitize_payload, sanitize_text
from ..services.job_models import JobInfo, JobMessageBuilder, JobMessageError
from ..services.sync_service import (
    TaskSourceAdapter, SyncError, SyncErrorKind, redact_sensitive)
from ..time_utils import to_business_naive

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://www.sxjob.net/openapi"
SUCCESS_CODE = 200            # 已真实验证：成功业务码 200（区别于 hnwb 的 0）
BUSINESS_AUTH_CODES = {90002, 90006}  # 90002 密钥验证失败；90006 密钥无权（已实测）
RATE_LIMIT_STATUS = 429
MAX_PAGES = 1000              # 分页死循环保护
DEFAULT_PAGE_LIMIT = 20

# 个人敏感字段（文档明示 mask_phone/敏感剔除；本地快照一律不落盘）
PERSONAL_SENSITIVE_KEYS = frozenset({
    "contact_name", "contact_mobile", "contact_phone", "mobile", "phone",
    "ip", "ip_address", "email", "wechat", "wx", "qq"})

# 待人工配置的统一原因（sxjob 职位无群/无计划时间——不猜测、不虚构）
SXJOB_PENDING_REASON = ("sxjob 职位任务：平台无目标群与计划发送时间，"
                        "待人工配置目标群映射与发送时间后执行")


def _to_local_naive(value) -> str:
    """ISO8601（含 UTC Z）→ Asia/Shanghai naive（R3 §3：固定业务时区，
    不依赖系统时区；委托 time_utils.to_business_naive）。"""
    return to_business_naive(value)


def _normalize_base_url(base_url: str) -> str:
    """sxjob 专项修复（H-015 取证根因）：base_url 防呆规范化。

    适配器内部按"根地址 + /job/list"拼 URL；用户把完整业务接口地址
    （如 https://www.sxjob.net/openapi/job/list）填进配置时，拼接会产生
    /job/list/job/list 重复路径 → 平台 422＋code=90006"该密钥无权访问
    此接口"（实测复现，docs/test_logs/sxjob_AB复现_20261224.log），并被
    误归类为 Key 无权限。

    对齐成功客户端语义（用户提供的 C# 参考逻辑：直接 GET src.url、Key 放
    x-api-key 头）：若配置的 URL 路径已含 /job/list，剥回其所在 OpenAPI
    根，后续拼接后请求的实际接口与用户所填 URL 完全一致，行为等价于
    "直接请求完整地址"。未含业务路径时行为零变化。仅影响 sxjob 适配器，
    hnwb 平台不经过本函数。
    """
    text = str(base_url or "").rstrip("/")
    if not text:
        return text
    try:
        parsed = urllib.parse.urlsplit(text)
    except ValueError:
        return text
    path = parsed.path.rstrip("/")
    if path.endswith("/job/list"):
        stripped = path[: -len("/job/list")].rstrip("/")
        text = urllib.parse.urlunsplit(
            (parsed.scheme, parsed.netloc, stripped, "", "")).rstrip("/")
        logger.warning("sxjob API 服务地址包含接口路径 /job/list，已自动剥回根地址"
                       "（避免重复拼接导致 422/90006）；建议配置填写 OpenAPI 根地址")
    return text


# sxjob 职位业务白名单（R3 §2：未知嵌套结构最小化保存——白名单外的键
# 任何深度一律丢弃；address=工作地点、title=职位名是业务必需字段，
# 白名单显式保留，优先于个人类启发式；凭据类绝对剔除）。
#
# TP-SXJOB-FILTER-001 增补：以下新增键全部来自已归档真实响应样本
# （docs/evidence_TP-API-001-R2/sxjob_02_job_list_min.json，递归脱敏版），
# 均属招聘公开发布信息（企业 ID/职位属性字典值/统计计数），**不含任何
# 个人标识**（联系人/手机/IP 仍在 PERSONAL_SENSITIVE_KEYS 中绝对剔除）。
# 增补目的：筛选弹窗的企业去重、本地二次过滤与结果展示需要这些字段。
SXJOB_JOB_KEEP_KEYS = frozenset({
    "id", "title", "name", "company_name", "salary_display",
    "salary_low", "salary_high", "address", "content",
    "job_detail_url", "is_validated", "expired_status_code",
    "created_at", "updated_at",
    # ---- TP-SXJOB-FILTER-001：真实样本已证实的公开字段 ----
    "company_id",           # 企业去重主键
    "subarea_id", "category_id", "region",   # 服务端筛选参数对应字段
    "work_type", "work_type_value",          # 全职/兼职（本地过滤）
    "edu", "edu_value", "work_years", "work_years_value",
    "welfare", "labels", "peoples",          # 福利/标签/招聘人数（本地过滤与展示）
    "views", "applies",                      # 浏览/投递数（只读展示）
    "expired_status", "salary_model", "salaryModel",
    "republish_at", "is_recommend", "newly",
})

# sxjob /job/list 查询参数白名单（TP-SXJOB-FILTER-001）。
# 依据：OpenAPI 声明（docs/evidence_TP-API-001-R2/sxjob_01_openapi_doc.json
# 参数段）＋已实测生效的 limit/offset/order。**白名单外的键绝不进入请求
# query**（防未证实参数污染请求、防被平台判为非法参数）。
# 除 limit/offset/order 外的参数尚未逐个实测：由 JobFilterService 首用
# 真实取证，若平台因此报错则回落为纯本地筛选（不谎报服务端生效）。
SXJOB_QUERY_WHITELIST = frozenset({
    "company_id", "subarea_id", "category_id", "is_validated", "keyword",
    "salary_low", "salary_high", "edu", "region", "work_years",
    "created_start", "created_end",
})


def strip_personal_fields(raw: dict) -> dict:
    """剔除个人敏感字段（联系人/手机/IP 等）＋递归凭据脱敏。返回新结构。

    R3 §2 强化：改为统一 sanitize_payload 白名单模式——仅保留业务必需
    字段（SXJOB_JOB_KEEP_KEYS），未知键任意深度全丢弃（fail closed），
    个人字段与凭据字段递归剔除，超长字符串截断、超深嵌套占位。"""
    if not isinstance(raw, dict):
        return {}
    return sanitize_payload(raw, keep_keys=SXJOB_JOB_KEEP_KEYS)


def map_sxjob_job(raw: dict) -> JobInfo:
    """sxjob 职位原始记录 → JobInfo 统一标准对象（字段映射已真实验证）。

    name=title、salary=salary_display（平台文案原样，不数值解析）、
    location=address、description=content；raw 为剔除敏感字段后的快照。
    """
    cleaned = strip_personal_fields(raw)
    return JobInfo(
        job_id=str(cleaned.get("id", "") or ""),
        name=str(cleaned.get("title", "") or ""),
        salary=str(cleaned.get("salary_display", "") or ""),
        location=str(cleaned.get("address", "") or ""),
        description=str(cleaned.get("content", "") or ""),
        requirements="",  # 平台未提供独立招聘要求字段（不虚构）
        simulated=False,
        source_detail="sxjob.net GET /openapi/job/list（真实只读取证验证）",
        raw=cleaned,
    )


class SxjobReadonlyClient:
    """sxjob.net OpenAPI 只读客户端（仅 GET /job/list；X-Api-Key 请求头）。

    错误分类：401/403/业务码90002/90006→AUTH；429→SERVER（限流）；
    其他 HTTP/业务码→SERVER；超时/连接失败→NETWORK；坏 JSON→FORMAT。
    所有异常消息不含 API Key。

    R3 §5 节流与退避：429（尊重 Retry-After 秒数）/5xx/连接与读取超时
    → 有上限指数退避＋随机抖动，最多重试 max_retries 次；重试耗尽抛
    SyncError（保留原分类，消息含重试次数）。AUTH/FORMAT/其他 4xx/
    业务错误码**不重试**（重试无意义且浪费平台配额）。退避等待封顶
    backoff_cap；Retry-After 超过封顶时放弃重试并明确报告（不长时间挂起）。
    限流/重试状态为实例私有——hnwb/sxjob 两平台完全隔离。
    """

    def __init__(self, base_url: str = DEFAULT_BASE_URL, api_key: str = "",
                 timeout: float = 15.0, max_retries: int = 3,
                 backoff_base: float = 0.5, backoff_cap: float = 8.0):
        # H-015：base_url 防呆规范化（用户误填完整接口地址时剥回根地址）；
        # 超时默认 15 秒对齐成功客户端参考逻辑（req.Timeout = 15000）。
        self.base_url = _normalize_base_url(str(base_url or DEFAULT_BASE_URL))
        self._api_key = str(api_key or "")
        self.timeout = float(timeout)
        self.max_retries = max(0, int(max_retries))
        self.backoff_base = max(0.0, float(backoff_base))
        self.backoff_cap = max(0.0, float(backoff_cap))

    def _get(self, path: str, params: Optional[dict] = None) -> dict:
        """只读 GET（含 R3 §5 退避重试）。params 只含业务参数，**绝不包含 API Key**。"""
        if not self._api_key:
            raise SyncError(SyncErrorKind.FORMAT,
                            "sxjob 平台 API Key 未配置：请先在平台数据同步页保存地址与 Key（只读模式）")
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json", "X-Api-Key": self._api_key}
        last_err: Optional[SyncError] = None
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(url, headers=headers, method="GET")
            retry_after = None
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read()
            except urllib.error.HTTPError as e:
                detail, biz_code = "", None
                try:
                    payload = json.loads(e.read().decode("utf-8", errors="replace"))
                    if isinstance(payload, dict):
                        # R3 §2：HTTP 错误响应体可能回显敏感内容，统一文本脱敏
                        detail = sanitize_text(payload.get("message") or "")
                        biz_code = payload.get("code")
                except Exception:
                    pass
                # 已实测：无权访问 HTTP 422＋code=90006 → 鉴权类（不重试）
                if biz_code in BUSINESS_AUTH_CODES or e.code in (401, 403):
                    raise SyncError(SyncErrorKind.AUTH,
                                    f"平台鉴权失败（HTTP {e.code}"
                                    + (f"，code={biz_code}" if biz_code is not None else "")
                                    + f"）：{detail or '请核对 API Key 及其接口权限'}") from None
                if e.code == RATE_LIMIT_STATUS:
                    retry_after = self._parse_retry_after(e.headers)
                    last_err = SyncError(SyncErrorKind.SERVER,
                                         f"HTTP 429：平台限流，请稍后重试（{detail or '无详情'}）")
                elif 500 <= e.code < 600:
                    last_err = SyncError(SyncErrorKind.SERVER,
                                         f"HTTP {e.code}：{detail or '服务端错误'}")
                else:
                    raise SyncError(SyncErrorKind.SERVER,
                                    f"HTTP {e.code}：{detail or '服务端错误'}") from None
            except (socket.timeout, TimeoutError):
                last_err = SyncError(SyncErrorKind.NETWORK, f"网络超时（{self.timeout} 秒）")
            except urllib.error.URLError as e:
                reason = getattr(e, "reason", e)
                if isinstance(reason, (socket.timeout, TimeoutError)):
                    last_err = SyncError(SyncErrorKind.NETWORK, f"网络超时（{self.timeout} 秒）")
                else:
                    last_err = SyncError(SyncErrorKind.NETWORK, f"网络错误：{sanitize_text(reason)}")
            except OSError as e:
                last_err = SyncError(SyncErrorKind.NETWORK, f"网络错误：{sanitize_text(e)}")
            else:
                return self._parse_payload(raw)
            # ---- 可重试错误：有上限指数退避＋抖动；Retry-After 优先 ----
            if attempt >= self.max_retries:
                raise SyncError(last_err.kind,
                                f"{last_err}（已重试 {attempt} 次仍失败，放弃本次请求）") from None
            if retry_after is not None and retry_after > self.backoff_cap:
                raise SyncError(last_err.kind,
                                f"{last_err}（平台 Retry-After={retry_after:g} 秒，超过退避上限 "
                                f"{self.backoff_cap:g} 秒：放弃重试，请稍后重新同步）") from None
            if retry_after is not None:
                delay = min(float(retry_after), self.backoff_cap)
            else:
                delay = min(self.backoff_base * (2 ** attempt), self.backoff_cap)
            delay += random.uniform(0, 0.3)   # 随机抖动，避免多客户端同步重试
            logger.warning("sxjob 请求失败（第 %s 次尝试）：%s；%.2f 秒后重试",
                           attempt + 1, last_err, delay)
            time.sleep(delay)
        raise last_err  # 理论不可达（循环内必返回或抛出）

    @staticmethod
    def _parse_retry_after(headers) -> Optional[float]:
        """解析 Retry-After（秒数形式）；HTTP-date/非法值 → None（回退指数退避）。"""
        try:
            value = headers.get("Retry-After") if headers is not None else None
        except Exception:
            return None
        if value is None:
            return None
        try:
            seconds = float(str(value).strip())
        except (TypeError, ValueError):
            return None
        return seconds if seconds >= 0 else None

    def _parse_payload(self, raw: bytes) -> dict:
        """响应体解析与业务码校验（FORMAT/AUTH 不重试；业务错误 SERVER 不重试）。"""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise SyncError(SyncErrorKind.FORMAT, "服务端返回非法 JSON（无法解析）") from None
        if not isinstance(payload, dict):
            raise SyncError(SyncErrorKind.FORMAT, "服务端响应结构非法（不是 JSON 对象）")
        code = payload.get("code")
        if isinstance(code, int) and code in BUSINESS_AUTH_CODES:
            raise SyncError(SyncErrorKind.AUTH,
                            f"平台鉴权失败（code={code}）：{sanitize_text(payload.get('message')) or '请核对 API Key'}")
        if isinstance(code, int) and code != SUCCESS_CODE:
            raise SyncError(SyncErrorKind.SERVER,
                            f"平台业务错误（code={code}）：{sanitize_text(payload.get('message')) or '无详情'}")
        return payload

    def job_list(self, limit: int = DEFAULT_PAGE_LIMIT, offset: int = 0,
                 order: Optional[str] = None,
                 filters: Optional[dict] = None) -> dict:
        """GET /job/list（唯一有证据接口）。分页 limit/offset 已真实验证；
        order=-id 已真实验证生效。

        TP-SXJOB-FILTER-001 扩展：可选 filters 字典，仅
        SXJOB_QUERY_WHITELIST 内的键会拼进 query（OpenAPI 已声明参数）；
        白名单外的键忽略并告警，**绝不进入请求**。filters=None/空 →
        与旧行为逐字节一致（同步链路 fetch_tasks 调用不受影响）。
        注意：白名单内参数除 limit/offset/order 外未逐个实测，调用方
        （JobFilterService）负责首用取证与失败回落。"""
        params = {"limit": int(limit), "offset": int(offset)}
        if order:
            params["order"] = str(order)
        if filters:
            for key, value in filters.items():
                if key not in SXJOB_QUERY_WHITELIST:
                    logger.warning("sxjob job_list 忽略非白名单查询参数：%s", key)
                    continue
                if value is None or value == "":
                    continue
                params[key] = value
        return self._get("/job/list", params)

    def health_check(self) -> dict:
        """连接测试：GET /job/list?limit=1（只读探测鉴权与可达性）。"""
        try:
            self.job_list(limit=1, offset=0)
        except SyncError as e:
            if e.kind == SyncErrorKind.AUTH:
                return {"ok": False, "simulated": False,
                        "message": f"sxjob 平台可达，但鉴权失败：{e}（请核对 API Key 及接口权限）"}
            return {"ok": False, "simulated": False,
                    "message": f"sxjob 平台连接测试失败：{e}"}
        return {"ok": True, "simulated": False,
                "message": "sxjob 平台只读接口可达，X-Api-Key 鉴权通过"
                           "（仅职位列表 GET，不调用任何写入接口；真实企微发送仍禁用）"}


class SxjobApiAdapter(TaskSourceAdapter):
    """sxjob 职位平台适配器：职位列表 → TaskPilot 统一任务对象。

    - 仅接入 /job/list（任务书：sxjob 唯一有证据接口，不得当任务接口）；
    - total 驱动分页（已真实验证）＋返回条数兜底＋MAX_PAGES 保护；
      R3 §5：页间节流/offset 回显校验/重复页与重复 ID 检测/total 变化告警/
      max_records 上限/单页失败附部分进度诊断（不冒充全量成功）；
    - 每条职位生成消息（真实短链）；无群/无计划时间 → paused 待人工配置；
    - 单条职位异常不丢批（记 {} 由引擎按格式错误拒绝）；
    - supports_incremental=False：平台无增量过滤证据，全量拉取＋引擎去重。
    """

    name = "sxjob"
    simulated = False
    supports_incremental = False

    def __init__(self, base_url: str = DEFAULT_BASE_URL, api_key: str = "",
                 timeout: float = 15.0, page_limit: int = DEFAULT_PAGE_LIMIT,
                 client: Optional[SxjobReadonlyClient] = None,
                 repo=None, node_service=None,
                 request_interval: float = 0.2, max_records: int = 20000,
                 max_retries: int = 3, backoff_base: float = 0.5,
                 backoff_cap: float = 8.0):
        # H-015：base_url 防呆规范化＋超时对齐成功客户端参考（15 秒）
        self.base_url = _normalize_base_url(str(base_url or DEFAULT_BASE_URL))
        self._api_key = str(api_key or "")
        self.page_limit = max(1, min(100, int(page_limit)))
        # R3 §5：页间请求间隔（可配置，安全默认 0.2 秒；测试可置 0）
        self.request_interval = max(0.0, float(request_interval))
        # R3 §5：单次拉取最大记录数保护（超限明确报错，不静默截断冒充全量）
        self.max_records = max(1, int(max_records))
        self.client = client or SxjobReadonlyClient(
            self.base_url, self._api_key, timeout=timeout,
            max_retries=max_retries, backoff_base=backoff_base, backoff_cap=backoff_cap)
        self.last_max_updated_at: Optional[str] = None
        self._repo = repo
        self._node = node_service
        self._builder = None

    def _get_builder(self) -> JobMessageBuilder:
        if self._builder is None:
            self._builder = JobMessageBuilder(repo=self._repo)
        return self._builder

    def _local_wxid(self):
        """本机已配置节点 wxid（假设声明：sxjob 职位无节点归属字段，
        归属本机节点；未配置/待确认返回 None，由引擎单节点规则拒绝）。"""
        if self._node is None:
            return None
        try:
            node = self._node.get_node()
        except Exception:
            return None
        from ..services.node_service import STATE_CONFIGURED
        if node.get("state") == STATE_CONFIGURED and node.get("wxid"):
            return str(node["wxid"])
        return None

    def fetch_tasks(self, updated_since=None) -> list[dict]:
        """职位列表全量拉取（total 驱动分页）→ 逐条映射统一任务对象。

        R3 §5 分页保护（全部自动化测试覆盖，tests/test_tp001r3.py）：
        - 页间 request_interval 节流（可配置，安全默认）；
        - offset 回显校验：响应 data.offset ≠ 请求 offset → FORMAT 错误；
        - 重复页检测：相邻满页首条 ID 相同 → FORMAT 错误（防死循环重复拉取）；
        - 重复 ID：跨页去重跳过＋计数告警（不重复入库）；
        - total 变化：记录告警不中断，以最新 total 为准；
        - 空页/条数不足/offset≥total → 正常终止；MAX_PAGES 死循环保护；
        - max_records 超限 → 明确报错（不静默截断冒充全量）；
        - 单页失败（客户端重试耗尽）→ 抛 SyncError 附部分进度诊断
          （已完成页数/已获取条数），**绝不返回部分列表冒充全量成功**；
          引擎整批失败不入库，下轮同步全量重拉＋去重即安全重试。
        """
        raw_items: list = []
        seen_ids: set = set()
        dup_skipped = 0
        offset = 0
        total = None
        pages_done = 0
        prev_page_ids = None
        for _page in range(MAX_PAGES):
            try:
                payload = self.client.job_list(limit=self.page_limit, offset=offset)
            except SyncError as e:
                raise SyncError(e.kind,
                                f"sxjob 分页拉取失败（已完成 {pages_done} 页、获取 {len(raw_items)} 条，"
                                f"offset={offset}）：{e}；本批不标记成功，"
                                "请稍后重新同步（引擎去重保证安全重试）") from None
            data = payload.get("data")
            if not isinstance(data, dict) or not isinstance(data.get("list"), list):
                raise SyncError(SyncErrorKind.FORMAT,
                                "sxjob 响应结构非法：data.list 缺失（与已验证真实形态不符）")
            # offset 回显校验（真实响应含 data.offset；缺失时跳过该项校验）
            echoed = data.get("offset")
            if isinstance(echoed, int) and echoed != offset:
                raise SyncError(SyncErrorKind.FORMAT,
                                f"sxjob 分页 offset 未前进：请求 {offset}，响应回显 {echoed}"
                                "（分页异常，终止拉取，不标记成功）")
            items = data["list"]
            new_total = data.get("total")
            if isinstance(new_total, int):
                if total is not None and new_total != total:
                    logger.warning("sxjob 分页期间 total 变化：%s → %s（以最新值为准，继续拉取）",
                                   total, new_total)
                total = new_total
            # 重复页检测：相邻满页的**完整 ID 序列**一致 → 平台分页未前进。
            # 仅首条相同不判重复页（跨页个别重复 ID 由下方去重处理，
            # 避免把合法数据误判为分页异常）。
            page_ids = [str(it.get("id", "") or "") if isinstance(it, dict) else ""
                        for it in items]
            if (page_ids and prev_page_ids is not None and page_ids == prev_page_ids
                    and len(items) >= self.page_limit):
                raise SyncError(SyncErrorKind.FORMAT,
                                f"sxjob 检测到重复页（offset={offset} 整页 ID 序列与上一页相同）："
                                "终止拉取，不标记成功")
            prev_page_ids = page_ids
            for item in items:
                if isinstance(item, dict):
                    iid = str(item.get("id", "") or "")
                    if iid:
                        if iid in seen_ids:
                            dup_skipped += 1
                            continue
                        seen_ids.add(iid)
                raw_items.append(item)
            pages_done += 1
            if len(raw_items) > self.max_records:
                raise SyncError(SyncErrorKind.FORMAT,
                                f"sxjob 单次拉取记录数超过保护上限 {self.max_records}"
                                f"（已获取 {len(raw_items)} 条）：终止拉取，不标记成功；"
                                "请缩小拉取范围或联系维护者调整上限")
            # 终止条件（已真实验证）：total 驱动；条数不足兜底；空页保护
            if not items or len(items) < self.page_limit:
                break
            offset += self.page_limit
            if total is not None and offset >= total:
                break
            if self.request_interval > 0:
                time.sleep(self.request_interval)   # R3 §5 页间节流
        if dup_skipped:
            logger.warning("sxjob 分页拉取发现 %s 条重复 ID，已去重跳过（不重复入库）", dup_skipped)
        records: list[dict] = []
        for raw in raw_items:
            if not isinstance(raw, dict):
                records.append({})  # 单条结构异常不丢批
                continue
            records.append(self._map_job_record(raw))
        self.last_max_updated_at = None  # 增量规则无证据：不推进游标
        logger.info("sxjob 只读拉取完成：%s 条职位（total=%s，%s 页，全量，仅职位列表接口）",
                    len(records), total, pages_done)
        return records

    def _map_job_record(self, raw: dict) -> dict:
        """职位原始记录 → ExternalTask 统一对象 → 引擎记录字典。"""
        job = map_sxjob_job(raw)
        ext = ExternalTask(
            external_task_id=job.job_id,
            platform="sxjob",  # 用户要求 3：每条任务记录平台来源
            title=job.name or f"sxjob职位{job.job_id}",
            wxid=self._local_wxid(),   # None → 引擎单节点规则拒绝（不虚构归属）
            group_name="",             # 平台无目标群：待人工映射
            message="",                # 下方职位消息链路填充
            scheduled_at="",           # 平台无计划发送时间：待人工配置
            status="pending",          # 平台无任务状态字段；force_paused 落 paused
            source="api",
            external_created_at=str(raw.get("created_at", "") or ""),
            external_updated_at=str(raw.get("updated_at", "") or ""),
        )
        record = ext.to_record()
        if ext.wxid is None:
            record["wxid"] = None
        record["raw"] = job.raw  # 已剔除个人敏感字段＋递归凭据脱敏
        # ---- 职位消息生成（真实短链；缺短链明确报错，绝不凭空拼接） ----
        detail_url = str(job.raw.get("job_detail_url") or "").strip()
        reasons = [SXJOB_PENDING_REASON]
        if not job.job_id:
            record["job_errors"] = ["职位 ID 缺失：无法生成职位消息（不伪造内容）"]
            record["force_paused_reason"] = "；".join(reasons + record["job_errors"])
            return record
        if not detail_url:
            record["job_errors"] = [f"职位 {job.job_id} 缺少平台详情短链 job_detail_url："
                                    "明确记录错误，不凭空拼接链接"]
        else:
            record["job_errors"] = []
        record["job_ids"] = [job.job_id]
        record["jobs"] = [job.to_dict()]
        record["detail_urls"] = {job.job_id: detail_url} if detail_url else {}
        # sxjob 透传字段（追溯/展示用；不参与调度猜测）
        record["company_name"] = job.raw.get("company_name")
        record["salary_display"] = job.raw.get("salary_display")
        record["salary_low"] = job.raw.get("salary_low")
        record["salary_high"] = job.raw.get("salary_high")
        record["job_detail_url"] = detail_url
        record["is_validated"] = job.raw.get("is_validated")
        record["expired_status_code"] = job.raw.get("expired_status_code")
        record["push_start_at"] = None  # 平台无此字段（不虚构）
        record["to_wxids_list"] = []    # 平台无目标群字段
        try:
            built = self._get_builder().build_for_task([job], detail_urls=record["detail_urls"])
        except JobMessageError as e:
            record["job_errors"].append(str(e))
            built = {"ok": False, "message": "", "errors": [str(e)]}
        if built.get("ok"):
            record["message"] = built.get("message") or ""
        else:
            record["job_errors"].extend(str(e) for e in built.get("errors") or [])
        if record["job_errors"]:
            reasons.extend(record["job_errors"])
        record["force_paused_reason"] = "；".join(reasons)
        return record