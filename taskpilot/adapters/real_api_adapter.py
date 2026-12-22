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
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from ..models import ExternalTask
from ..services.sync_service import (
    TaskSourceAdapter, SyncError, SyncErrorKind, redact_sensitive)

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://www.hnwb.net/openapi"
MAX_PAGES = 1000          # 分页死循环保护
DEFAULT_PAGE_LIMIT = 20   # 文档描述 limit/offset/order；schema 未完整声明，待真实验证

# 业务错误码 → 分类（90002 已实测为鉴权失败；其余码值待 OpenAPI 核对，
# 未知业务码一律按 SERVER 保守处理，不猜测语义）
BUSINESS_AUTH_CODES = {90002}
# 限流 HTTP 状态码
RATE_LIMIT_STATUS = 429


# TP-API-001-R2 §五：平台数字状态 → TaskPilot 外部标准状态**明确映射表**。
# 语义依据：任务书唯一明示 status=3=推送中；其余数字 1~7 的平台语义未经
# OpenAPI/真实响应核实，**一律安全暂停（paused）并记录原因**，不猜测语义、
# 绝不映射为可执行态。真实核实后只改本表（集中管理，文档同步更新）。
# 字符串状态原样透传，由 ExternalStatusService 统一映射（未知→paused）。
REAL_STATUS_MAP = {
    1: "paused",     # 语义待验证 → 安全暂停
    2: "paused",     # 语义待验证 → 安全暂停
    3: "sending",    # 推送中（任务书明示）：绝不当等待任务再次发送；
                     # sending 不在标准映射内 → 本地 paused（不可调度）
    4: "paused",     # 语义待验证 → 安全暂停
    5: "paused",     # 语义待验证 → 安全暂停
    6: "paused",     # 语义待验证 → 安全暂停
    7: "paused",     # 语义待验证 → 安全暂停
}


def map_real_status(raw_status):
    """平台状态 → (标准外部状态字符串, 安全暂停原因或空)。

    数字（含数字字符串）查 REAL_STATUS_MAP；未知数字/未知字符串 → paused
    ＋明确原因（任务书 §五.5：未知状态安全暂停并记录原因）。"""
    text = str(raw_status if raw_status is not None else "").strip()
    if not text:
        return "paused", "平台任务状态为空：按安全策略暂停，等待核实"
    try:
        num = int(text)
    except (TypeError, ValueError):
        return text.lower(), ""  # 字符串状态透传（标准五态/未知由状态服务处理）
    if num in REAL_STATUS_MAP:
        mapped = REAL_STATUS_MAP[num]
        if num == 3:
            return mapped, ("平台状态 3（推送中）：平台正在推送，不得当作等待任务再次发送；"
                            "本地安全暂停，等待平台推送结果核实")
        return mapped, f"平台状态 {num} 语义待验证：按安全策略暂停，不执行，等待 OpenAPI/真实响应核实"
    return "paused", f"未知平台数字状态 {num}：按安全策略暂停，不执行，等待澄清"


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
                 client: Optional[HnwbReadonlyClient] = None,
                 group_mapping=None, repo=None, detail_interval: float = 0.2):
        self.base_url = str(base_url or DEFAULT_BASE_URL).rstrip("/")
        self._api_key = str(api_key or "")
        self.page_limit = max(1, min(100, int(page_limit)))
        self.client = client or HnwbReadonlyClient(self.base_url, self._api_key, timeout=timeout)
        self.last_max_updated_at: Optional[str] = None
        # TP-API-001-R2：人工群映射服务（缺省按 repo 自建；无 repo 时未映射一律待处理）
        self.group_mapping = group_mapping
        if self.group_mapping is None and repo is not None:
            from ..services.group_mapping_service import GroupMappingService
            self.group_mapping = GroupMappingService(repo)
        self._repo = repo
        # R2 §二.9：限制并发——详情/职位请求**串行**＋请求间隔限流（默认 0.2s，可配）
        self.detail_interval = max(0.0, float(detail_interval))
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
        """
        # 未配置 Key 时绝不发请求（防止空鉴权打到真实平台；旧占位语义豁免见测试说明）
        if not self._api_key and self.client._api_key == "":
            raise SyncError(SyncErrorKind.FORMAT,
                            "真实平台 API Key 未配置：请先在平台数据同步页保存地址与 Key（只读模式）")
        raw_items: list = []
        offset = 0
        for _page in range(MAX_PAGES):
            payload = self.client.task_list(limit=self.page_limit, offset=offset)
            items = extract_list_payload(payload, "data", "list", "rows", "items", "tasks")
            raw_items.extend(items)
            if len(items) < self.page_limit:
                break
            offset += self.page_limit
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
                record["detail_error"] = {"kind": e.kind.value, "reason": str(e)}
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

    def _combine_detail(self, record: dict, raw: dict, detail: dict) -> None:
        """列表记录＋详情响应组合（R2 P0-1/P0-3）：messages 解析职位 ID →
        职位获取 → 链接 → 消息生成；失败明确记录，不伪造消息。"""
        from ..services.job_info_service import parse_job_ids_from_detail
        record["detail_raw"] = redact_sensitive(detail)  # 详情原始（递归脱敏）供追溯
        record["messages_raw"] = redact_sensitive(detail.get("messages"))
        # 详情字段补充：列表缺失时用详情同名字段（不猜测替代键）
        if not record.get("title") and detail.get("title"):
            record["title"] = str(detail["title"])
        # wxid 以列表为准：NULL/空语义必须保留（单节点规则——空值不得执行，
        # 详情回填会把不可执行任务变成可执行，保守不回填）。
        for key in ("remark", "statistics", "job_ids", "extra_job_ids"):
            if key in detail:
                record[key] = redact_sensitive(detail[key])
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
        - scheduled_at 使用 push_start_at（带时区→本地 naive；时区规则：
          平台时间按 ISO8601 带时区解析后转本机本地时间存储）；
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
        record["raw"] = raw  # 原始字段保留（引擎 _redacted_raw 递归脱敏后存快照）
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