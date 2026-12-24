"""真实平台只读 API 客户端与适配器（TP-API-001-R1，0.1.8-R1）。

接口依据：TP-API-001-R1 任务书给定路径 + 用户提供的 hnwb.net OpenAPI
（文档核对状态见 docs/OpenAPI接口映射_TP-API-001-R1.md；**未经真实响应
验证的字段/参数在映射文档中标注"待验证"**）。

OpenAPI 根：https://www.hnwb.net/openapi
鉴权：请求头 X-Api-Key（**绝不放 URL 查询参数**；日志/异常/报告不含 Key）。
本阶段**只读**：仅 GET，不调用创建/修改/删除/回填/发送接口。

已实测（2026-12-22，无 Key 公开探测）：
- GET /openapi/ 返回 {"code":90002,"message":"密钥验证失败"}——网关存在，
  业务错误码在 HTTP 层之外（本客户端同时处理 HTTP 错误与业务 code）。

架构边界：
- HnwbReadonlyClient：纯 HTTP 只读客户端（列表/详情/群列表/群标签/职位），
  返回原始 dict，不做业务映射；
- RealApiAdapter：TaskSourceAdapter 实现，把任务列表原始记录映射为
  ExternalTask 标准对象记录（SyncService 只认标准对象）；
- 职位解析/消息生成在 services/job_info_service.py 与 job_models.py，
  不在适配器内混入 UI/发送逻辑。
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
from ..services.sync_service import (
    TaskSourceAdapter, SyncError, SyncErrorKind, redact_sensitive)
from ..time_utils import to_business_naive

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://www.hnwb.net/openapi"
MAX_PAGES = 1000          # 分页死循环保护
DEFAULT_PAGE_LIMIT = 20   # 文档描述 limit/offset/order；schema 未完整声明，待真实验证

# 业务错误码 → 分类（90002 已实测为鉴权失败；其余码值待 OpenAPI 核对，
# 未知业务码一律按 SERVER 保守处理，不猜测语义）
BUSINESS_AUTH_CODES = {90002}
# 限流 HTTP 状态码
RATE_LIMIT_STATUS = 429


# TP-API-001-R3 §4：平台数字状态 → TaskPilot 外部标准状态**明确映射表**。
# 语义依据：用户提供的 OpenAPI 权威枚举——1 创建中 / 2 等待中 / 3 推送中 /
# 4 已完成 / 5 已取消 / 6 已超时 / 7 重推中（R2 曾因语义未核实全部保守 paused，
# R3 按确认语义逐项修订；映射依据与安全策略见
# docs/状态映射核对说明_TP-API-001-R3.md）。
# 安全边界（不因语义确认而放宽）：
# - 2 等待中 → pending 仅表示"平台等待发送"语义，实际可执行仍须通过
#   wxid 精确匹配、单群人工映射、消息生成、时间校验与发送守卫；真实发送禁用。
# - 3/7 推送中/重推中 → sending（外部在途态，不在 EXTERNAL_TO_LOCAL 标准
#   映射内 → 本地 paused 不可调度），绝不当作等待任务再次发送。
# - 4/5/6 终态 → completed/cancelled/stopped，不入可发送队列；
#   repository.apply_external_status 的 allowed_from 保护禁止终态复活。
# - 1 创建中 → paused（平台未就绪，状态待核验）；非永久冻结：重复同步路径
#   随平台状态推进经 apply_external_status 条件更新。
# - 未知数字/空值 → paused＋"状态待核验"（fail closed，不猜测语义）。
# 字符串状态原样透传，由 ExternalStatusService 统一映射（未知→paused）。
REAL_STATUS_MAP = {
    1: "paused",      # 创建中：平台尚未就绪，状态待核验，暂不调度
    2: "pending",     # 等待中：平台等待发送语义（仍受全部发送守卫约束）
    3: "sending",     # 推送中：平台在途，本地 paused 不可调度，不得再发
    4: "completed",   # 已完成：终态，不入可发送队列
    5: "cancelled",   # 已取消：终态，不入可发送队列
    6: "stopped",     # 已超时：终态语义，不可调度
    7: "sending",     # 重推中：平台在途重推，同 3 策略，不得本地再发
}


def map_real_status(raw_status):
    """平台状态 → (标准外部状态字符串, 安全说明原因或空)。

    数字（含数字字符串）查 REAL_STATUS_MAP（R3 §4 权威语义）；
    未知数字/空值 → paused＋"状态待核验"（fail closed）；
    字符串状态透传（标准五态/未知由 ExternalStatusService 处理）。"""
    text = str(raw_status if raw_status is not None else "").strip()
    if not text:
        return "paused", "平台任务状态为空：状态待核验，按安全策略暂停，等待核实"
    try:
        num = int(text)
    except (TypeError, ValueError):
        return text.lower(), ""  # 字符串状态透传（标准五态/未知由状态服务处理）
    if num in REAL_STATUS_MAP:
        mapped = REAL_STATUS_MAP[num]
        if num == 1:
            return mapped, ("平台状态 1（创建中）：任务尚未就绪，状态待核验，暂不调度；"
                            "平台状态推进后重复同步将自动更新（非永久冻结）")
        if num == 2:
            # 等待中=平台等待发送语义；不附加暂停原因（可调度语义），
            # 但执行仍受 wxid/群映射/消息/时间/发送守卫全部约束。
            return mapped, ""
        if num in (3, 7):
            label = "推送中" if num == 3 else "重推中"
            return mapped, (f"平台状态 {num}（{label}）：平台正在推送，不得当作等待任务再次发送；"
                            "本地安全暂停，等待平台推送结果核实")
        # 4/5/6 终态：语义已确认，无需暂停原因（终态天然不可调度）
        return mapped, ""
    return "paused", f"未知平台数字状态 {num}：状态待核验，按安全策略暂停，不执行，等待澄清"


def parse_to_wxids(value) -> list:
    """to_wxids 解析（R2 §三）：逗号分隔字符串或数组 → 完整外部群标识列表。

    去空白、去空项、去重保序。**绝不只取第一个后静默丢弃其他群**。"""
    if isinstance(value, (list, tuple)):
        items = [str(v).strip() for v in value if v is not None]
    elif isinstance(value, str):
        items = [p.strip() for p in value.split(",")]
    elif value is None:
        items = []
    else:
        items = [str(value).strip()]
    out = []
    for it in items:
        if it and it not in out:
            out.append(it)
    return out


def _to_local_naive(value) -> str:
    """ISO8601（含 Z/offset）→ Asia/Shanghai naive（R3 §3：固定业务时区，
    不依赖系统时区；委托 time_utils.to_business_naive）；
    无时区按平台文档口径＝北京时间解释；非法原样返回（引擎记格式错误）。"""
    return to_business_naive(value)


class HnwbReadonlyClient:
    """hnwb.net OpenAPI 只读客户端（仅 GET；X-Api-Key 请求头鉴权）。

    错误分类：401/403/业务码90002→AUTH；429→SERVER（限流，消息标注）；
    其他 HTTP→SERVER；超时/连接失败→NETWORK；坏 JSON/结构非法→FORMAT。
    所有异常消息不含 API Key。

    TP-API-002：退避重试对齐 sxjob（sxjob_api_adapter.py:134-204 同口径）——
    仅对 429/5xx/网络类可重试错误做有上限指数退避＋抖动，Retry-After 优先；
    AUTH/FORMAT/业务错误码一律不重试（重试无意义且放大无效流量）。
    """

    def __init__(self, base_url: str = DEFAULT_BASE_URL, api_key: str = "",
                 timeout: float = 10.0, max_retries: int = 3,
                 backoff_base: float = 0.5, backoff_cap: float = 8.0):
        self.base_url = str(base_url or DEFAULT_BASE_URL).rstrip("/")
        self._api_key = str(api_key or "")
        self.timeout = float(timeout)
        self.max_retries = max(0, int(max_retries))
        self.backoff_base = max(0.0, float(backoff_base))
        self.backoff_cap = max(0.0, float(backoff_cap))

    def _get(self, path: str, params: Optional[dict] = None) -> dict:
        """只读 GET（含 API-002 退避重试）。params 只含业务参数，**绝不包含 API Key**。"""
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
                detail = ""
                try:
                    payload = json.loads(e.read().decode("utf-8", errors="replace"))
                    if isinstance(payload, dict):
                        err = payload.get("error")
                        # R3 §2：HTTP 错误响应体可能回显敏感内容，统一文本脱敏
                        detail = sanitize_text(payload.get("message")
                                               or (err.get("message", "") if isinstance(err, dict) else ""))
                except Exception:
                    pass
                if e.code in (401, 403):
                    raise SyncError(SyncErrorKind.AUTH,
                                    f"HTTP {e.code}：{detail or '服务端错误'}") from None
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
            logger.warning("hnwb 请求失败（第 %s 次尝试）：%s；%.2f 秒后重试",
                           attempt + 1, last_err, delay)
            time.sleep(delay)
        raise last_err  # 理论不可达（循环内必返回或抛出）

    def _parse_payload(self, raw: bytes) -> dict:
        """响应体解析与业务码校验（FORMAT/AUTH/SERVER 业务错误一律不重试）。

        成功码口径（待真实样例裁定，见 API契约与阻塞项清单_TP-API-002.md）：
        文档描述 code=0 为成功；既有保守行为同时接受 200。未知业务码按
        SERVER 处理（不猜测语义）。"""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise SyncError(SyncErrorKind.FORMAT, "服务端返回非法 JSON（无法解析）") from None
        if not isinstance(payload, dict):
            raise SyncError(SyncErrorKind.FORMAT, "服务端响应结构非法（不是 JSON 对象）")
        # 业务错误码（HTTP 200 但 code 非成功）：90002 鉴权失败已实测
        code = payload.get("code")
        if isinstance(code, int) and code != 0 and code in BUSINESS_AUTH_CODES:
            raise SyncError(SyncErrorKind.AUTH,
                            f"平台鉴权失败（code={code}）：{sanitize_text(payload.get('message')) or '请核对 API Key'}")
        if isinstance(code, int) and code != 0 and code not in (200,):
            # 未知业务码：保守按服务端错误，message 统一文本脱敏（R3 §2）
            raise SyncError(SyncErrorKind.SERVER,
                            f"平台业务错误（code={code}）：{sanitize_text(payload.get('message')) or '无详情'}")
        return payload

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

    # ---- 只读接口（路径以任务书/OpenAPI 为准） ----
    def task_list(self, limit: int = DEFAULT_PAGE_LIMIT, offset: int = 0,
                  order: Optional[str] = None) -> dict:
        """GET /wxb-task/list。分页参数 limit/offset/order 来自文档描述，
        schema 未完整声明——实际响应结构以真实验证为准（见映射文档）。"""
        params = {"limit": int(limit), "offset": int(offset)}
        if order:
            params["order"] = str(order)
        return self._get("/wxb-task/list", params)

    def task_detail(self, task_id) -> dict:
        """GET /wxb-task/detail?id=任务ID（messages 为 JSON 字符串，
        结构解析在 job_info_service，须以真实脱敏样例为据）。"""
        tid = str(task_id or "").strip()
        if not tid:
            raise SyncError(SyncErrorKind.FORMAT, "任务 ID 为空：无法查询详情")
        return self._get("/wxb-task/detail", {"id": tid})

    def group_list(self) -> dict:
        """GET /qwb/group-list（外部群列表：id/chat_id/name/owner 等）。"""
        return self._get("/qwb/group-list")

    def group_label_list(self) -> dict:
        """GET /qwb/group-label/list（群标签 ID 与名称）。"""
        return self._get("/qwb/group-label/list")

    def job_info(self, job_id) -> dict:
        """GET /job/info（职位数据 API，非页面）。请求参数名以 OpenAPI
        实际定义为准；当前按文档惯例使用 id，**待真实验证**（映射文档标注）。"""
        jid = str(job_id or "").strip()
        if not jid:
            raise SyncError(SyncErrorKind.FORMAT, "职位 ID 为空：无法查询职位信息")
        return self._get("/job/info", {"id": jid})

    def health_check(self) -> dict:
        """连接测试：GET /wxb-task/list?limit=1（只读探测鉴权与可达性）。
        返回 {"ok","message","simulated":False}；不伪造成功。"""
        try:
            self.task_list(limit=1, offset=0)
        except SyncError as e:
            if e.kind == SyncErrorKind.AUTH:
                return {"ok": False, "simulated": False,
                        "message": f"真实平台可达，但鉴权失败：{e}（请核对 API Key）"}
            return {"ok": False, "simulated": False,
                    "message": f"真实平台连接测试失败：{e}"}
        return {"ok": True, "simulated": False,
                "message": "真实平台只读接口可达，X-Api-Key 鉴权通过（本阶段仅只读，"
                           "不调用任何写入/发送接口；真实企微发送仍禁用）"}


def extract_list_payload(payload: dict, *candidate_keys: str) -> list:
    """从响应中提取列表数据。OpenAPI schema 未完整声明时的保守提取：
    依次尝试候选键（data/list/rows/items/tasks/groups/labels），
    均不命中时抛 FORMAT（不猜测结构）。"""
    for key in candidate_keys:
        value = payload.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            for inner in ("list", "rows", "items", "records", "data"):
                if isinstance(value.get(inner), list):
                    return value[inner]
    raise SyncError(SyncErrorKind.FORMAT,
                    f"响应中未找到列表数据（尝试键：{candidate_keys}；结构待 OpenAPI 核对）")


class RealApiAdapter(TaskSourceAdapter):
    """真实 hnwb.net 平台任务同步适配器（只读）。

    与 HttpMockApiAdapter 完全分离：simulated=False；字段映射集中在
    _map_record，外部字段变化只改此处。分页/状态枚举未经真实验证前
    按保守策略处理（未知状态由 ExternalStatusService 落 paused）。

    supports_incremental=False：真实平台增量规则（order/updated 过滤）
    未验证，先全量拉取+引擎去重，不冒进推进游标。
    """

    name = "real"
    simulated = False
    supports_incremental = False

    def __init__(self, base_url: str = DEFAULT_BASE_URL, api_key: str = "",
                 timeout: float = 10.0, page_limit: int = DEFAULT_PAGE_LIMIT,
                 client: Optional[HnwbReadonlyClient] = None,
                 group_mapping=None, repo=None, detail_interval: float = 0.2,
                 list_interval: float = 0.2, max_records: int = 20000,
                 max_retries: int = 3, backoff_base: float = 0.5,
                 backoff_cap: float = 8.0):
        self.base_url = str(base_url or DEFAULT_BASE_URL).rstrip("/")
        self._api_key = str(api_key or "")
        self.page_limit = max(1, min(100, int(page_limit)))
        self.client = client or HnwbReadonlyClient(
            self.base_url, self._api_key, timeout=timeout,
            max_retries=max_retries, backoff_base=backoff_base,
            backoff_cap=backoff_cap)
        # TP-API-002：单次拉取记录数保护上限（对齐 sxjob，超限明确报错不静默截断）
        self.max_records = max(1, int(max_records))
        self.last_max_updated_at: Optional[str] = None
        # TP-API-001-R2：人工群映射服务（缺省按 repo 自建；无 repo 时未映射一律待处理）
        self.group_mapping = group_mapping
        if self.group_mapping is None and repo is not None:
            from ..services.group_mapping_service import GroupMappingService
            self.group_mapping = GroupMappingService(repo)
        self._repo = repo
        # R2 §二.9：限制并发——详情/职位请求**串行**＋请求间隔限流（默认 0.2s，可配）
        self.detail_interval = max(0.0, float(detail_interval))
        # R3 §5：列表分页页间节流（可配置，安全默认 0.2s；测试可置 0）。
        # 重试策略本轮仅 sxjob（任务书 §5 范围），hnwb 保持 R2 错误分类行为。
        self.list_interval = max(0.0, float(list_interval))
        self._job_service = None

    def _get_job_service(self):
        """职位链路服务（懒加载，避免模块循环导入；真实只读源 simulated=False）。"""
        if self._job_service is None:
            from ..services.job_info_service import JobInfoService
            self._job_service = JobInfoService(client=self.client, simulated=False, repo=self._repo)
        return self._job_service

    def fetch_tasks(self, updated_since=None) -> list[dict]:
        """R2 P0-1：列表分页聚合 → 逐条详情 → messages 解析职位 ID →
        /job/info → 消息生成 → 列表+详情组合统一对象。

        - **禁止假设列表存在 message 字段**（消息只能来自详情 messages/职位链路）；
        - 单条详情失败：record 带 detail_error（任务 ID+原因），不伪造、不静默、
          不导致整批失败（任务书 §二.6/7）；
        - 串行＋detail_interval 请求间隔限流（§二.9）；去重由引擎 external_id 保证；
        - 分页终止条件（保守）：返回条数 < limit，或达到 MAX_PAGES。
          **真实分页语义未经真实 API 验证，不得据本地桩宣称真实分页成功**。

        TP-API-002 分页保护（对齐 sxjob R3 §5 同口径，tests/test_tp_api_002.py）：
        - 单页失败（客户端重试耗尽）→ 抛 SyncError 附部分进度诊断
          （已完成页数/已获取条数/offset），**绝不返回部分列表冒充全量成功**；
        - offset 回显校验：响应 data.offset 为整数且 ≠ 请求 offset → FORMAT
          （hnwb 分页语义待真实验证，仅在响应确实回显 offset 时才校验）；
        - 重复页检测：相邻满页整页 ID 序列一致 → FORMAT（防死循环重复拉取）；
        - 跨页重复 ID：去重跳过＋计数告警（不重复入库）；
        - max_records 超限 → 明确报错（不静默截断冒充全量）。
        """
        # 未配置 Key 时绝不发请求（防止空鉴权打到真实平台；旧占位语义豁免见测试说明）
        if not self._api_key and self.client._api_key == "":
            raise SyncError(SyncErrorKind.FORMAT,
                            "真实平台 API Key 未配置：请先在平台数据同步页保存地址与 Key（只读模式）")
        raw_items: list = []
        seen_ids: set = set()
        dup_skipped = 0
        offset = 0
        pages_done = 0
        prev_page_ids = None
        for _page in range(MAX_PAGES):
            try:
                payload = self.client.task_list(limit=self.page_limit, offset=offset)
            except SyncError as e:
                raise SyncError(e.kind,
                                f"hnwb 分页拉取失败（已完成 {pages_done} 页、获取 {len(raw_items)} 条，"
                                f"offset={offset}）：{e}；本批不标记成功，"
                                "请稍后重新同步（引擎去重保证安全重试）") from None
            data = payload.get("data")
            # offset 回显校验（仅当响应回显整数 offset 时；缺失跳过——分页语义待验证）
            if isinstance(data, dict):
                echoed = data.get("offset")
                if isinstance(echoed, int) and echoed != offset:
                    raise SyncError(SyncErrorKind.FORMAT,
                                    f"hnwb 分页 offset 未前进：请求 {offset}，响应回显 {echoed}"
                                    "（分页异常，终止拉取，不标记成功）")
            items = extract_list_payload(payload, "data", "list", "rows", "items", "tasks")
            # 重复页检测：相邻满页整页 ID 序列一致 → 平台分页未前进
            page_ids = [str(it.get("id", "") or "") if isinstance(it, dict) else ""
                        for it in items]
            if (page_ids and prev_page_ids is not None and page_ids == prev_page_ids
                    and len(items) >= self.page_limit):
                raise SyncError(SyncErrorKind.FORMAT,
                                f"hnwb 检测到重复页（offset={offset} 整页 ID 序列与上一页相同）："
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
                                f"hnwb 单次拉取记录数超过保护上限 {self.max_records}"
                                f"（已获取 {len(raw_items)} 条）：终止拉取，不标记成功；"
                                "请缩小拉取范围或联系维护者调整上限")
            if len(items) < self.page_limit:
                break
            offset += self.page_limit
            if self.list_interval > 0:
                time.sleep(self.list_interval)   # R3 §5 列表页间节流
        if dup_skipped:
            logger.warning("hnwb 分页拉取发现 %s 条重复 ID，已去重跳过（不重复入库）", dup_skipped)
        records: list[dict] = []
        for raw in raw_items:
            if not isinstance(raw, dict):
                records.append({})  # 单条结构异常不丢批：引擎记格式错误
                continue
            record = self._map_record(raw)
            ext_id = str(record.get("external_task_id") or "")
            if record.get("unsupported"):
                # 客户任务（type=2）：不请求详情，引擎明确记暂不支持
                records.append(record)
                continue
            if not ext_id:
                records.append(record)  # 缺 ID 由引擎按格式错误拒绝
                continue
            if self.detail_interval > 0:
                time.sleep(self.detail_interval)  # 限流：避免短时间大量请求真实平台
            try:
                payload = self.client.task_detail(ext_id)
            except SyncError as e:
                record["detail_error"] = {"kind": e.kind.value, "reason": sanitize_text(e)}
                logger.warning("任务 %s 详情获取失败（%s）：%s（不伪造消息，整批继续）",
                               ext_id, e.kind.value, e)
                records.append(record)
                continue
            except Exception as e:
                record["detail_error"] = {"kind": SyncErrorKind.FORMAT.value,
                                          "reason": f"详情响应处理异常：{type(e).__name__}"}
                records.append(record)
                continue
            detail = payload.get("data") if isinstance(payload.get("data"), dict) else payload
            self._combine_detail(record, raw, detail)
            records.append(record)
        self.last_max_updated_at = None  # 增量规则未验证：不推进游标
        logger.info("真实平台只读拉取完成：%s 条（列表+详情组合，全量，增量规则待验证）", len(records))
        return records

    @staticmethod
    def _sanitize_messages(messages):
        """messages 字段脱敏（R3 §2）：JSON 字符串先解析→递归脱敏→再序列化；
        解析失败按自由文本 sanitize_text（打码凭据/个人值）；结构体直接递归。"""
        if isinstance(messages, str):
            try:
                parsed = json.loads(messages)
            except (ValueError, TypeError):
                return sanitize_text(messages)
            if isinstance(parsed, (dict, list)):
                return json.dumps(sanitize_payload(parsed), ensure_ascii=False, default=str)
            return messages
        return sanitize_payload(messages)

    def _combine_detail(self, record: dict, raw: dict, detail: dict) -> None:
        """列表记录＋详情响应组合（R2 P0-1/P0-3）：messages 解析职位 ID →
        职位获取 → 链接 → 消息生成；失败明确记录，不伪造消息。"""
        from ..services.job_info_service import parse_job_ids_from_detail
        # R3 §2：详情快照统一 sanitize_payload（凭据＋个人敏感全递归剔除，
        # 超长截断/超深占位）；messages 为 JSON 字符串时解析后递归脱敏
        record["detail_raw"] = sanitize_payload(detail)
        record["messages_raw"] = self._sanitize_messages(detail.get("messages"))
        # 详情字段补充：列表缺失时用详情同名字段（不猜测替代键）
        if not record.get("title") and detail.get("title"):
            record["title"] = str(detail["title"])
        # wxid 以列表为准：NULL/空语义必须保留（单节点规则——空值不得执行，
        # 详情回填会把不可执行任务变成可执行，保守不回填）。
        for key in ("remark", "statistics", "job_ids", "extra_job_ids"):
            if key in detail:
                record[key] = sanitize_payload(detail[key])
        if not record.get("scheduled_at"):
            record["scheduled_at"] = _to_local_naive(detail.get("push_start_at"))
        # 职位链路：messages → 职位 ID → /job/info → 链接 → 消息（P0-3）
        try:
            built = self._get_job_service().build_task_message(detail)
        except Exception as e:
            logger.exception("任务 %s 职位消息链路异常", record.get("external_task_id"))
            record["job_parse"] = {"job_ids": [], "sources": [],
                                   "errors": [f"职位链路异常：{type(e).__name__}"]}
            record["force_paused_reason"] = (
                f"职位消息生成异常（{type(e).__name__}）：安全暂停待处理，不伪造消息")
            return
        record["job_parse"] = built.get("parse") or {}
        record["job_ids"] = list(built.get("job_ids") or [])
        record["jobs"] = [j.to_dict() for j in built.get("jobs") or []]
        record["detail_urls"] = dict(built.get("detail_urls") or {})
        record["job_errors"] = list(built.get("errors") or [])
        if built.get("ok"):
            record["message"] = built.get("message") or ""
        else:
            reasons = "；".join(str(e) for e in built.get("errors") or []) or "未知原因"
            record["force_paused_reason"] = (
                f"职位消息生成失败：{reasons}（安全暂停待处理，不伪造消息内容）")

    def _map_record(self, raw: dict) -> dict:
        """真实平台原始记录 → ExternalTask 标准对象 → 引擎记录字典（R2 §五字段清单）。

        - **消息绝不取自列表**（OpenAPI 列表无 message 字段；消息来自详情
          messages/职位链路，在 _combine_detail 填充）；
        - scheduled_at 使用 push_start_at（R3 §3：按 ISO8601 解析后统一转
          Asia/Shanghai 业务时区 naive 存储，不依赖系统时区）；
        - delayed_time 含义未经核实：**仅原样记录，不纳入调度计算**（§五.2）；
        - 数字状态查 REAL_STATUS_MAP（status=3 推送中不可再发送；未知安全暂停）；
        - type=2 客户任务明确 unsupported（第一版只处理群任务 type=1）；
        - to_wxids 完整解析＋人工映射（多群/未映射→paused 待处理，绝不静默丢弃）。
        """
        to_list = parse_to_wxids(raw.get("to_wxids"))
        task_type = raw.get("type")
        status_norm, status_reason = map_real_status(raw.get("status"))
        ext = ExternalTask(
            external_task_id=str(raw.get("id", "") or ""),
            platform="hnwb",  # R2 用户要求 3：每条任务记录平台来源
            title=str(raw.get("title", "") or ""),
            wxid=raw.get("wxid"),  # None 保持 NULL 语义（引擎拒绝）
            group_name="",         # 群名由下方映射策略决定（绝不自动等同外部标识）
            message="",            # R2：列表无消息，详情链路填充
            scheduled_at=_to_local_naive(raw.get("push_start_at")),
            status=status_norm,
            source="api",
            external_created_at=str(raw.get("created_at", "") or ""),
            external_updated_at=str(raw.get("updated_at", "") or ""),
        )
        record = ext.to_record()
        if ext.wxid is None:
            record["wxid"] = None
        # R3 §2：入库前统一递归脱敏（凭据＋个人敏感；wxid/to_wxids/title 等
        # 业务必需键不在剔除集合，单节点匹配与群映射不受影响）；
        # 引擎 _redacted_raw 仍有 sanitize_payload 兜底（双层防护）。
        record["raw"] = sanitize_payload(raw)
        # ---- R2 §五字段清单透传（追溯/展示用，不参与调度猜测） ----
        record["task_type"] = task_type
        record["source_platform"] = raw.get("source")
        record["create_source"] = raw.get("create_source")
        record["to_wxids_list"] = to_list
        record["target_count"] = raw.get("target_count")
        record["delayed_time"] = raw.get("delayed_time")  # 含义未核实：仅记录，不调度
        record["push_start_at"] = raw.get("push_start_at")
        record["push_end_at"] = raw.get("push_end_at")
        record["success_count"] = raw.get("success_count")
        record["lose_count"] = raw.get("lose_count")
        record["platform_status"] = raw.get("status")
        # ---- 安全暂停原因汇总（未映射/多群/未知状态/推送中） ----
        reasons: list = []
        if status_reason:
            reasons.append(status_reason)
        # ---- type 区分（R2 §三）：type=2 客户任务第一版明确暂不支持 ----
        try:
            type_num = int(str(task_type).strip()) if task_type is not None and str(task_type).strip() else None
        except (TypeError, ValueError):
            type_num = None
        if type_num == 2:
            record["unsupported"] = "customer_task"
            return record
        if task_type is not None and type_num != 1:
            reasons.append(f"未知任务类型 {task_type!r}：第一版仅支持群任务（type=1），安全暂停待确认")
        # ---- 多群映射策略（R2 §三，明确文档化，绝不静默丢弃） ----
        # v1 策略：单群且已人工映射 → 可执行（group_name=本机企微实际群名）；
        # 单群未映射 / 多群（无论映射与否）/ 无目标群 → paused 待处理，
        # 原因列明全部外部群标识与逐群映射结果；完整列表保留在 to_wxids_list/raw。
        resolutions = []
        for cid in to_list:
            if self.group_mapping is not None:
                name, state = self.group_mapping.resolve_chat_id(cid)
            else:
                name, state = None, "unmapped"
            resolutions.append({"chat_id": cid, "mapped_name": name, "state": state})
        record["group_resolutions"] = resolutions
        if not to_list:
            reasons.append("任务未指定目标群（to_wxids 为空）：待处理，需人工确认目标群")
        elif len(to_list) == 1 and resolutions[0]["state"] == "mapped":
            record["group_name"] = resolutions[0]["mapped_name"]
        else:
            desc = "；".join(
                f"{r['chat_id']}→{r['mapped_name']}" if r["state"] == "mapped"
                else f"{r['chat_id']}（未映射）" for r in resolutions)
            if len(to_list) > 1:
                reasons.append(f"多群任务（{len(to_list)} 个目标群）：第一版仅单群已映射任务可执行，"
                               f"全部群标识已保留待人工确认：{desc}")
            else:
                reasons.append(f"外部群 {to_list[0]} 未映射：请在群配置管理页人工确认映射后再执行"
                               f"（外部群标识绝不自动等同本机企微群名）")
        if reasons:
            record["force_paused_reason"] = "；".join(reasons)
        return record