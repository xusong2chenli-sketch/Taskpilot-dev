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
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from ..models import ExternalTask
from ..services.sync_service import TaskSourceAdapter, SyncError, SyncErrorKind

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://www.hnwb.net/openapi"
MAX_PAGES = 1000          # 分页死循环保护
DEFAULT_PAGE_LIMIT = 20   # 文档描述 limit/offset/order；schema 未完整声明，待真实验证

# 业务错误码 → 分类（90002 已实测为鉴权失败；其余码值待 OpenAPI 核对，
# 未知业务码一律按 SERVER 保守处理，不猜测语义）
BUSINESS_AUTH_CODES = {90002}
# 限流 HTTP 状态码
RATE_LIMIT_STATUS = 429


def _to_local_naive(value) -> str:
    """带时区 ISO8601 → 本地 naive；无时区/非法原样返回（引擎记格式错误）。"""
    from datetime import datetime
    text = str(value or "").strip()
    if not text:
        return text
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return text
    if dt.tzinfo is None:
        return text
    return dt.astimezone().strftime("%Y-%m-%dT%H:%M:%S")


class HnwbReadonlyClient:
    """hnwb.net OpenAPI 只读客户端（仅 GET；X-Api-Key 请求头鉴权）。

    错误分类：401/403/业务码90002→AUTH；429→SERVER（限流，消息标注）；
    其他 HTTP→SERVER；超时/连接失败→NETWORK；坏 JSON/结构非法→FORMAT。
    所有异常消息不含 API Key。
    """

    def __init__(self, base_url: str = DEFAULT_BASE_URL, api_key: str = "",
                 timeout: float = 10.0):
        self.base_url = str(base_url or DEFAULT_BASE_URL).rstrip("/")
        self._api_key = str(api_key or "")
        self.timeout = float(timeout)

    def _get(self, path: str, params: Optional[dict] = None) -> dict:
        """只读 GET。params 只含业务参数，**绝不包含 API Key**。"""
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json", "X-Api-Key": self._api_key}
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                payload = json.loads(e.read().decode("utf-8", errors="replace"))
                if isinstance(payload, dict):
                    err = payload.get("error")
                    detail = str(payload.get("message")
                                 or (err.get("message", "") if isinstance(err, dict) else ""))
            except Exception:
                pass
            if e.code in (401, 403):
                kind = SyncErrorKind.AUTH
            elif e.code == RATE_LIMIT_STATUS:
                raise SyncError(SyncErrorKind.SERVER,
                                f"HTTP 429：平台限流，请稍后重试（{detail or '无详情'}）") from None
            else:
                kind = SyncErrorKind.SERVER
            raise SyncError(kind, f"HTTP {e.code}：{detail or '服务端错误'}") from None
        except (socket.timeout, TimeoutError):
            raise SyncError(SyncErrorKind.NETWORK, f"网络超时（{self.timeout} 秒）") from None
        except urllib.error.URLError as e:
            reason = getattr(e, "reason", e)
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise SyncError(SyncErrorKind.NETWORK, f"网络超时（{self.timeout} 秒）") from None
            raise SyncError(SyncErrorKind.NETWORK, f"网络错误：{reason}") from None
        except OSError as e:
            raise SyncError(SyncErrorKind.NETWORK, f"网络错误：{e}") from None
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
                            f"平台鉴权失败（code={code}）：{payload.get('message') or '请核对 API Key'}")
        if isinstance(code, int) and code != 0 and code not in (200,):
            # 未知业务码：保守按服务端错误，保留原始 message（不含 Key）
            raise SyncError(SyncErrorKind.SERVER,
                            f"平台业务错误（code={code}）：{payload.get('message') or '无详情'}")
        return payload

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
                 client: Optional[HnwbReadonlyClient] = None):
        self.base_url = str(base_url or DEFAULT_BASE_URL).rstrip("/")
        self._api_key = str(api_key or "")
        self.page_limit = max(1, min(100, int(page_limit)))
        self.client = client or HnwbReadonlyClient(self.base_url, self._api_key, timeout=timeout)
        self.last_max_updated_at: Optional[str] = None

    def fetch_tasks(self, updated_since=None) -> list[dict]:
        """分页聚合拉取任务列表（limit/offset）。失败抛 SyncError。

        分页终止条件（保守）：返回条数 < limit，或达到 MAX_PAGES。
        真实分页语义（total/has_more）待验证后在映射文档更新。
        """
        # 未配置 Key 时绝不发请求（防止空鉴权打到真实平台；旧占位语义豁免见测试说明）
        if not self._api_key and self.client._api_key == "":
            raise SyncError(SyncErrorKind.FORMAT,
                            "真实平台 API Key 未配置：请先在平台数据同步页保存地址与 Key（只读模式）")
        records: list[dict] = []
        offset = 0
        for _page in range(MAX_PAGES):
            payload = self.client.task_list(limit=self.page_limit, offset=offset)
            items = extract_list_payload(payload, "data", "list", "rows", "items", "tasks")
            for raw in items:
                if not isinstance(raw, dict):
                    records.append({})  # 单条结构异常不丢批：引擎记格式错误
                    continue
                records.append(self._map_record(raw))
            if len(items) < self.page_limit:
                break
            offset += self.page_limit
        self.last_max_updated_at = None  # 增量规则未验证：不推进游标
        logger.info("真实平台只读拉取完成：%s 条（全量，增量规则待验证）", len(records))
        return records

    @staticmethod
    def _map_record(raw: dict) -> dict:
        """真实平台原始记录 → ExternalTask 标准对象 → 引擎记录字典。

        字段依据任务书 §二.1 列出的字段（id/标题/wxid/状态/to_wxids/
        发送时间/创建时间等）；**具体字段名待 OpenAPI 与真实响应核对**，
        当前映射采用文档描述的直接字段名，未命中时留空由引擎校验拒绝，
        不猜测替代字段。原始字段保留在 raw 供追溯（脱敏在引擎侧）。
        """
        # to_wxids 为目标群标识列表：原样保留首个标识作为外部群名线索，
        # 完整列表进 raw；与本机企微群绝不自动等同（映射走 GroupMappingService）
        to_wxids = raw.get("to_wxids")
        group_hint = ""
        if isinstance(to_wxids, list) and to_wxids:
            group_hint = str(to_wxids[0] or "")
        elif isinstance(to_wxids, str):
            group_hint = to_wxids
        ext = ExternalTask(
            external_task_id=str(raw.get("id", "") or ""),
            title=str(raw.get("title", "") or ""),
            wxid=raw.get("wxid"),  # None 保持 NULL 语义（引擎拒绝）
            group_name=group_hint,
            message=str(raw.get("message", "") or ""),
            scheduled_at=_to_local_naive(raw.get("send_time") or raw.get("scheduled_at")),
            status=str(raw.get("status", "") or "pending"),
            source="api",
            external_created_at=str(raw.get("created_at", "") or ""),
            external_updated_at=str(raw.get("updated_at", "") or ""),
        )
        record = ext.to_record()
        if ext.wxid is None:
            record["wxid"] = None
        record["raw"] = raw  # 原始字段保留（引擎 _redacted_raw 脱敏后存快照）
        return record