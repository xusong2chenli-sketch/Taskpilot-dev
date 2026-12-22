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
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from ..models import ExternalTask
from ..services.job_models import JobInfo, JobMessageBuilder, JobMessageError
from ..services.sync_service import (
    TaskSourceAdapter, SyncError, SyncErrorKind, redact_sensitive)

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
    """ISO8601（含 UTC Z）→ 本地 naive；无时区/非法原样返回。"""
    from datetime import datetime
    text = str(value or "").strip()
    if not text:
        return text
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return text
    if dt.tzinfo is None:
        return text
    return dt.astimezone().strftime("%Y-%m-%dT%H:%M:%S")


def strip_personal_fields(raw: dict) -> dict:
    """剔除个人敏感字段（联系人/手机/IP 等）＋递归凭据脱敏。返回新结构。"""
    if not isinstance(raw, dict):
        return {}
    cleaned = {k: v for k, v in raw.items()
               if str(k).lower() not in PERSONAL_SENSITIVE_KEYS}
    return redact_sensitive(cleaned)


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
    """

    def __init__(self, base_url: str = DEFAULT_BASE_URL, api_key: str = "",
                 timeout: float = 10.0):
        self.base_url = str(base_url or DEFAULT_BASE_URL).rstrip("/")
        self._api_key = str(api_key or "")
        self.timeout = float(timeout)

    def _get(self, path: str, params: Optional[dict] = None) -> dict:
        """只读 GET。params 只含业务参数，**绝不包含 API Key**。"""
        if not self._api_key:
            raise SyncError(SyncErrorKind.FORMAT,
                            "sxjob 平台 API Key 未配置：请先在平台数据同步页保存地址与 Key（只读模式）")
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json", "X-Api-Key": self._api_key}
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            detail, biz_code = "", None
            try:
                payload = json.loads(e.read().decode("utf-8", errors="replace"))
                if isinstance(payload, dict):
                    detail = str(payload.get("message") or "")
                    biz_code = payload.get("code")
            except Exception:
                pass
            # 已实测：无权访问 HTTP 422＋code=90006 → 鉴权类（Key 权限不足）
            if biz_code in BUSINESS_AUTH_CODES or e.code in (401, 403):
                raise SyncError(SyncErrorKind.AUTH,
                                f"平台鉴权失败（HTTP {e.code}"
                                + (f"，code={biz_code}" if biz_code is not None else "")
                                + f"）：{detail or '请核对 API Key 及其接口权限'}") from None
            if e.code == RATE_LIMIT_STATUS:
                raise SyncError(SyncErrorKind.SERVER,
                                f"HTTP 429：平台限流，请稍后重试（{detail or '无详情'}）") from None
            raise SyncError(SyncErrorKind.SERVER,
                            f"HTTP {e.code}：{detail or '服务端错误'}") from None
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
        code = payload.get("code")
        if isinstance(code, int) and code in BUSINESS_AUTH_CODES:
            raise SyncError(SyncErrorKind.AUTH,
                            f"平台鉴权失败（code={code}）：{payload.get('message') or '请核对 API Key'}")
        if isinstance(code, int) and code != SUCCESS_CODE:
            raise SyncError(SyncErrorKind.SERVER,
                            f"平台业务错误（code={code}）：{payload.get('message') or '无详情'}")
        return payload

    def job_list(self, limit: int = DEFAULT_PAGE_LIMIT, offset: int = 0,
                 order: Optional[str] = None) -> dict:
        """GET /job/list（唯一有证据接口）。分页 limit/offset 已真实验证；
        order=-id 已真实验证生效。其余筛选参数（company_id/keyword 等）
        文档存在但本阶段不使用（执行范围最小化）。"""
        params = {"limit": int(limit), "offset": int(offset)}
        if order:
            params["order"] = str(order)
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
    - 每条职位生成消息（真实短链）；无群/无计划时间 → paused 待人工配置；
    - 单条职位异常不丢批（记 {} 由引擎按格式错误拒绝）；
    - supports_incremental=False：平台无增量过滤证据，全量拉取＋引擎去重。
    """

    name = "sxjob"
    simulated = False
    supports_incremental = False

    def __init__(self, base_url: str = DEFAULT_BASE_URL, api_key: str = "",
                 timeout: float = 10.0, page_limit: int = DEFAULT_PAGE_LIMIT,
                 client: Optional[SxjobReadonlyClient] = None,
                 repo=None, node_service=None):
        self.base_url = str(base_url or DEFAULT_BASE_URL).rstrip("/")
        self._api_key = str(api_key or "")
        self.page_limit = max(1, min(100, int(page_limit)))
        self.client = client or SxjobReadonlyClient(self.base_url, self._api_key, timeout=timeout)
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
        """职位列表全量拉取（total 驱动分页）→ 逐条映射统一任务对象。"""
        raw_items: list = []
        offset = 0
        total = None
        for _page in range(MAX_PAGES):
            payload = self.client.job_list(limit=self.page_limit, offset=offset)
            data = payload.get("data")
            if not isinstance(data, dict) or not isinstance(data.get("list"), list):
                raise SyncError(SyncErrorKind.FORMAT,
                                "sxjob 响应结构非法：data.list 缺失（与已验证真实形态不符）")
            items = data["list"]
            raw_items.extend(items)
            if isinstance(data.get("total"), int):
                total = data["total"]
            # 终止条件（已真实验证）：total 驱动；条数不足兜底；空页保护
            if not items or len(items) < self.page_limit:
                break
            offset += self.page_limit
            if total is not None and offset >= total:
                break
        records: list[dict] = []
        for raw in raw_items:
            if not isinstance(raw, dict):
                records.append({})  # 单条结构异常不丢批
                continue
            records.append(self._map_job_record(raw))
        self.last_max_updated_at = None  # 增量规则无证据：不推进游标
        logger.info("sxjob 只读拉取完成：%s 条职位（total=%s，全量，仅职位列表接口）",
                    len(records), total)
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