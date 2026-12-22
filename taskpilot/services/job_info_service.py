"""职位信息获取与任务详情解析服务（TP-API-001-R1，0.1.8-R1）。

流程（任务书 §五）：外部平台任务 → 获取任务详情 → 解析职位 ID →
获取职位数据（/job/info）→ 生成详情链接（JobDetailUrlBuilder）→
生成群消息（JobMessageBuilder）。

真实性边界：
- messages 是 JSON 字符串（任务书 §二.2）。**内部结构必须以真实脱敏
  样例为据**；真实样例未取得前，本服务只实现"结构探针"式保守解析：
  递归扫描明确命名的职位 ID 键（job_id/job_ids/extra_job_ids），
  不猜测未知键名、不从无关字段随机取值。解析失败必须记录明确原因。
- 任务详情的 job_ids / extra_job_ids 顶层字段（任务书给定）优先使用。
- 多职位任务：全部职位逐一获取；任一失败明确记录，不静默丢失。
- 模拟模式与真实模式共用 JobInfo 标准对象（simulated 标志区分）。
"""
import json
import logging
from typing import Optional

from ..adapters.real_api_adapter import HnwbReadonlyClient, extract_list_payload
from ..security_utils import redact_credentials
from .job_models import JobInfo, JobMessageBuilder, JobMessageError
from .job_detail_url import JobDetailUrlBuilder
from .sync_service import SyncError, SyncErrorKind

logger = logging.getLogger(__name__)

# messages/详情中明确命名的职位 ID 键（任务书给定 + 直接命名惯例；
# 真实样例取证后如有出入，只改此集合与解析函数，不影响调用方）
JOB_ID_KEYS = ("job_id", "job_ids", "extra_job_ids")
# 单值职位 ID 键（messages 内嵌对象可能用单数形式）
JOB_ID_SINGLE_KEYS = ("job_id", "jobId")


def _collect_job_ids(value, found: list, path: str = "") -> None:
    """递归扫描明确命名的职位 ID 键。只认 JOB_ID_KEYS/JOB_ID_SINGLE_KEYS，
    不猜测其他键名；数字/字符串 ID 统一字符串化，去重保序。"""
    if isinstance(value, dict):
        for key, item in value.items():
            here = f"{path}.{key}" if path else key
            if key in JOB_ID_KEYS or key in JOB_ID_SINGLE_KEYS:
                if isinstance(item, (list, tuple)):
                    for one in item:
                        text = str(one).strip() if one is not None else ""
                        if text and text not in found:
                            found.append(text)
                elif item is not None:
                    text = str(item).strip()
                    if text and text not in found:
                        found.append(text)
            elif isinstance(item, (dict, list)):
                _collect_job_ids(item, found, here)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _collect_job_ids(item, found, f"{path}[{i}]")


def parse_job_ids_from_detail(detail: dict) -> dict:
    """从任务详情解析职位 ID 列表。

    返回 {"job_ids": [...], "sources": [...], "errors": [...]}：
    - 顶层 job_ids / extra_job_ids（任务书给定字段）优先；
    - messages 为 JSON 字符串时先 json.loads 再递归扫描明确命名键；
    - messages 解析失败（非法 JSON/非字符串）记录明确原因，不猜测；
    - 未找到任何职位 ID → errors 记录"未发现职位 ID"，job_ids 为空。
    """
    found: list = []
    sources: list = []
    errors: list = []
    for key in ("job_ids", "extra_job_ids"):
        value = detail.get(key)
        if isinstance(value, (list, tuple)):
            for one in value:
                text = str(one).strip() if one is not None else ""
                if text and text not in found:
                    found.append(text)
                    sources.append(f"detail.{key}")
        elif value is not None and str(value).strip():
            text = str(value).strip()
            if text not in found:
                found.append(text)
                sources.append(f"detail.{key}")
    messages = detail.get("messages")
    if messages is not None:
        parsed = None
        if isinstance(messages, str):
            try:
                parsed = json.loads(messages)
            except (ValueError, TypeError):
                errors.append("messages 不是合法 JSON 字符串：无法解析内部结构"
                              "（需真实脱敏样例核对结构，不猜测）")
        elif isinstance(messages, (dict, list)):
            parsed = messages  # 已是结构化数据（部分接口可能直接返回对象）
        else:
            errors.append(f"messages 类型非法（{type(messages).__name__}）：无法解析职位 ID")
        if parsed is not None:
            before = len(found)
            _collect_job_ids(parsed, found)
            if len(found) > before:
                sources.append("detail.messages（明确命名键扫描）")
    if not found and not errors:
        errors.append("任务详情与 messages 中均未发现职位 ID（不随机取值、不错误关联职位）")
    return {"job_ids": found, "sources": sources, "errors": errors}


def map_job_info(raw: dict, simulated: bool = False, source_detail: str = "") -> JobInfo:
    """原始职位响应 → JobInfo 标准对象。

    字段名依据任务书 §三列出的语义（职位 ID/名称/薪资/地点/描述/要求），
    当前按直接命名惯例映射（id/name/salary/location/description/
    requirements），**具体字段以 OpenAPI 实际定义与真实响应为准**，
    核对后只改本函数。未命中字段留空（消息层标注"未提供"，不虚构）。
    """
    data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    return JobInfo(
        job_id=str(data.get("id", "") or data.get("job_id", "") or ""),
        name=str(data.get("name", "") or data.get("title", "") or ""),
        salary=str(data.get("salary", "") or ""),
        location=str(data.get("location", "") or data.get("address", "") or ""),
        description=str(data.get("description", "") or data.get("intro", "") or ""),
        requirements=str(data.get("requirements", "") or data.get("requirement", "") or ""),
        simulated=simulated,
        source_detail=source_detail or ("模拟职位数据" if simulated else "GET /job/info"),
        # R3 §2：快照凭据脱敏升级为统一递归实现（任意深度 dict/list，
        # 键名大小写/驼峰/下划线归一化；R2 仅剔顶层五个键）
        raw=redact_credentials(data),
    )


class JobInfoService:
    """职位信息获取服务（真实只读 / 模拟注入两用）。

    client：HnwbReadonlyClient（真实）或任何实现 job_info(job_id)->dict
    的对象（测试桩/模拟源）。模拟源必须传 simulated=True。
    """

    def __init__(self, client=None, simulated: bool = False,
                 url_builder: Optional[JobDetailUrlBuilder] = None,
                 message_builder: Optional[JobMessageBuilder] = None, repo=None):
        self.client = client
        self.simulated = bool(simulated)
        self.url_builder = url_builder or JobDetailUrlBuilder()
        self.message_builder = message_builder or JobMessageBuilder(repo=repo, url_builder=self.url_builder)

    def fetch_job(self, job_id) -> JobInfo:
        """获取单个职位。失败抛 SyncError（分类保留）；空 ID 抛 FORMAT。"""
        if self.client is None:
            raise SyncError(SyncErrorKind.FORMAT, "职位数据源未配置：无法获取职位信息")
        payload = self.client.job_info(job_id)
        job = map_job_info(payload, simulated=self.simulated,
                           source_detail="模拟职位数据（未连接真实平台）" if self.simulated
                           else "GET /job/info（真实只读）")
        if not job.job_id:
            job.job_id = str(job_id).strip()  # 响应未回带 ID 时用请求 ID（明确可追溯）
        return job

    def build_task_message(self, detail: dict) -> dict:
        """任务详情 → 职位消息全流程。

        返回 {"ok", "message", "jobs", "job_ids", "detail_urls", "errors",
              "simulated", "parse"}：
        - 解析失败/无职位 ID：ok=False + 明确原因（不生成虚假内容）；
        - 任一职位获取失败：ok=False + 逐条错误（多职位不静默丢失）；
        - 成功：职位信息（jobs）与详情链接（detail_urls）分别保存。
        """
        parse = parse_job_ids_from_detail(detail or {})
        result = {"ok": False, "message": "", "jobs": [], "job_ids": parse["job_ids"],
                  "detail_urls": {}, "errors": list(parse["errors"]),
                  "simulated": self.simulated, "parse": parse}
        if not parse["job_ids"]:
            return result
        jobs = []
        for jid in parse["job_ids"]:
            try:
                jobs.append(self.fetch_job(jid))
            except SyncError as e:
                result["errors"].append(f"职位 {jid} 获取失败（{e.kind.value}）：{e}")
            except Exception as e:
                logger.exception("职位 %s 获取异常", jid)
                result["errors"].append(f"职位 {jid} 获取异常：{type(e).__name__}")
        if result["errors"]:
            result["jobs"] = jobs
            return result  # 明确拒绝：不产出部分职位消息
        urls = {}
        for job in jobs:
            try:
                urls[job.job_id] = self.url_builder.build(job.job_id)
            except ValueError as e:
                result["errors"].append(f"职位 {job.job_id} 链接生成失败：{e}")
        if result["errors"]:
            result["jobs"] = jobs
            return result
        built = self.message_builder.build_for_task(jobs, detail_urls=urls)
        result.update({"ok": built["ok"], "message": built["message"],
                       "jobs": jobs, "detail_urls": urls})
        result["errors"].extend(built["errors"])
        return result