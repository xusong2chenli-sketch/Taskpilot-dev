"""API 同步模块（0.1.1 起，0.1.6 TP-016 完善）。

真实性说明：外部业务平台 API 资料尚未提供，本模块只包含：
- TaskSourceAdapter 抽象适配器接口（真实平台接入时实现 fetch_tasks 即可替换）；
- MockTaskAdapter 模拟数据源（明确标注模拟，不代表真实连通）；
- 错误分类、字段校验、去重与入库统计；
- 0.1.6：七项同步统计、外部任务标准快照（task_external_meta）、外部状态
  映射落库、节点修改期间拒绝导入、同一时间禁止重复同步（服务层互斥锁）。
不得据此声称已接通外部业务平台。
"""
import json
import logging
import sqlite3
import threading
from abc import ABC, abstractmethod
from datetime import datetime
from enum import Enum
from typing import Optional

from ..models import Task
from ..repository import TaskRepository
from .node_service import NodeService, STATE_CONFIGURED, normalize_wxid
from .scheduler import SCHEDULED_AT_FORMAT

logger = logging.getLogger(__name__)

class SyncErrorKind(str, Enum):
    """同步错误分类（规范 5.3：网络/鉴权/服务端/格式/重复）。"""
    NETWORK = "network"
    AUTH = "auth"
    SERVER = "server"
    FORMAT = "format"
    DUPLICATE = "duplicate"

class SyncError(Exception):
    """带分类的同步异常。message 不得包含令牌、密码等敏感信息。"""
    def __init__(self, kind: SyncErrorKind, message: str):
        super().__init__(message)
        self.kind = kind

class TaskSourceAdapter(ABC):
    """外部任务数据源适配器接口。真实平台适配器须依据用户提供的正式 API 资料实现。"""
    name: str = "abstract"
    simulated: bool = False

    @abstractmethod
    def fetch_tasks(self) -> list[dict]:
        """拉取任务记录列表；失败时抛出 SyncError（带分类）。"""
        raise NotImplementedError

class MockTaskAdapter(TaskSourceAdapter):
    """模拟数据源：返回固定示例任务，仅用于开发测试，不连接任何外部平台。"""
    name = "mock"
    simulated = True

    def __init__(self, records: Optional[list[dict]] = None, error: Optional[SyncError] = None):
        self._records = records if records is not None else [
            {"external_task_id": "MOCK-001", "wxid": "demo_wxid", "group_name": "模拟测试群",
             "message": "这是一条模拟同步的示例消息", "scheduled_at": "2099-01-01T09:00:00"},
        ]
        self._error = error

    def fetch_tasks(self) -> list[dict]:
        if self._error is not None:
            raise self._error
        return list(self._records)

def normalize_scheduled_at(value: str) -> str:
    """校验并归一计划时间为标准存储格式（本地时间、无时区）。

    接受 "%Y-%m-%dT%H:%M:%S" 与 "%Y-%m-%d %H:%M:%S" 两种输入；
    非法/空值抛 SyncError(FORMAT)。带时区偏移的输入本轮拒绝（存储约定为 naive 本地时间）。
    """
    text = str(value or "").strip()
    if not text:
        raise SyncError(SyncErrorKind.FORMAT, "计划时间为空")
    for fmt in (SCHEDULED_AT_FORMAT, "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).strftime(SCHEDULED_AT_FORMAT)
        except ValueError:
            continue
    raise SyncError(SyncErrorKind.FORMAT, f"计划时间格式非法：{text!r}（要求 YYYY-MM-DDTHH:MM:SS 本地时间）")

# TP-API-001-R2 P1：递归敏感字段过滤（任务书 §六）。
# 覆盖顶层字典/嵌套字典/字典中的数组/数组中的字典；键名大小写不敏感。
SENSITIVE_KEYS = frozenset({"api_key", "apikey", "token", "secret", "password", "authorization"})


def redact_sensitive(obj):
    """递归移除凭据类字段（TP-API-001-R3：统一委托 security_utils）。

    dict：敏感键整项移除，其余值递归处理；list/tuple：逐项递归；
    其他类型原样返回。不修改入参（返回新结构）。供任务列表/详情/职位/
    群信息缓存与错误日志快照统一复用（R2 §六）。
    R3 强化：键名归一化匹配（大小写/下划线/驼峰/连字符）＋凭据别名扩充
    （cookie/access_token 等），实现集中在 security_utils.redact_credentials。
    """
    from ..security_utils import redact_credentials
    return redact_credentials(obj)


def _sanitized_reason(exc) -> str:
    """错误原因文本统一脱敏（R3 §2：异常/服务端回显不得携带敏感值）。"""
    from ..security_utils import sanitize_text
    return sanitize_text(exc)


def _business_now_str() -> str:
    """当前业务时间存储字符串（R3 §3：固定 Asia/Shanghai，不依赖系统时区）。"""
    from ..time_utils import business_now_str
    return business_now_str()


class SyncService:
    """外部平台同步入口。默认不配置适配器：sync_now() 保持占位语义；
    注入 MockTaskAdapter 时执行的是明确标注的模拟同步。"""

    def __init__(self, repo: TaskRepository, adapter: Optional[TaskSourceAdapter] = None,
                 node_service: Optional[NodeService] = None,
                 api_config=None, task_group=None, status_service=None, events=None):
        self.repo = repo
        self.adapter = adapter
        # 0.1.4 单机单节点：同步导入必须与本机唯一节点 wxid 精确匹配（P0-03）
        self.node = node_service or NodeService(repo.db)
        # 0.1.6 TP-016：可选注入配置/状态服务（缺省自建，旧调用不受影响）
        if api_config is None:
            from .api_config_service import ApiConfigService
            api_config = ApiConfigService(repo)
        if task_group is None:
            from .task_group_service import TaskGroupService
            task_group = TaskGroupService(repo)
        if status_service is None:
            from .external_status_service import ExternalStatusService
            status_service = ExternalStatusService(repo)
        self.api_config = api_config
        self.task_group = task_group
        self.status_service = status_service
        # TP-CALLBACK-001：可选事件总线（缺省 None＝零行为变化，不发布任何事件）
        self.events = events
        # 同一时间禁止重复启动多个同步任务（服务层互斥；workers 另有 _busy 防重入）
        self._sync_lock = threading.Lock()

    def _emit(self, event_type: str, payload: dict):
        """TP-CALLBACK-001：发布同步事件（未注入总线即空操作；发布异常绝不影响同步）。"""
        if self.events is None:
            return
        try:
            self.events.publish_simple(event_type, "sync", payload)
        except Exception as exc:  # noqa: BLE001 —— 事件发布失败不得破坏同步结果
            logger.error("事件发布失败（不影响同步本身）：%s", exc)

    def _node_change_locked(self) -> bool:
        """节点修改进行中（0.1.5 互斥锁存在）：导入拒绝，避免半配置态入库。"""
        from ..migrations import NODE_CHANGE_LOCK_KEY
        return self.repo.get_setting(NODE_CHANGE_LOCK_KEY) is not None

    @staticmethod
    def _redacted_raw(item: dict) -> tuple:
        """原始报文脱敏摘要：移除凭据类字段后 JSON 化，供追溯（不含 Key）。

        TP-API-001-R2 P1：改为**全递归**过滤（redact_sensitive）——顶层、
        嵌套字典、字典中的数组、数组中的字典全覆盖（任务书 §六）；
        R1 只过滤顶层与 raw 一层，嵌套凭据会随快照落库，本轮修复。
        TP-API-001-R3 P0：兜底升级为 sanitize_payload——凭据＋个人敏感
        字段（联系人/手机/邮箱/证件/地址/IP/微信标识）全递归剔除，
        未知超长/超深结构最小化保存（任务书 §2）。"""
        from ..security_utils import sanitize_payload
        cleaned = sanitize_payload(item)
        try:
            return json.dumps(cleaned, ensure_ascii=False, default=str), "已移除凭据类字段（api_key/token 等，递归过滤）"
        except (TypeError, ValueError):
            return "", "原始报文无法序列化，仅保留标准字段快照"

    def _apply_content_change(self, existing: dict, item: dict, index: int, errors: list) -> bool:
        """TP-API-001：重复任务的内容变更检测与条件更新。返回是否实际更新。

        触发条件：item 带 updated_at 且与已存 external_updated_at 不同（推进），
        且内容字段（title/group_name/message/scheduled_at）至少一项变化。
        旧 MockTaskAdapter 记录无 updated_at → 不触发（旧行为零变化）。
        wxid 变更：不更新执行归属；与本机节点不匹配时按安全策略置 paused。
        sending/needs_review/终态：仓储条件更新拒绝，只记日志（发送保护）。"""
        new_updated = str(item.get("updated_at", "") or "").strip()
        old_updated = str(existing.get("external_updated_at") or "").strip()
        if not new_updated or new_updated == old_updated:
            return False
        # wxid 变更保护：单节点规则不因内容更新被绕过
        new_wxid = item.get("wxid")
        new_wxid_text = "" if new_wxid is None else str(new_wxid)
        if new_wxid_text != (existing.get("wxid") or ""):
            ok, reason = self.node.validate_task_wxid(new_wxid_text)
            if not ok:
                try:
                    self.status_service.apply_external_status(
                        existing["id"], "paused", source="api",
                        reason=f"外部任务 wxid 变更且与本机节点不匹配，按安全策略暂停：{reason}")
                except Exception as e:
                    logger.error("wxid 变更保护落库异常（任务 %s 保留原状态）：%s", existing["id"], e)
                errors.append({"index": index, "external_task_id": existing.get("external_task_id"),
                               "kind": "wxid_change", "reason": "外部任务 wxid 变更，不更新执行归属"})
            return False
        fields = {}
        for key in ("title", "group_name", "message"):
            new_val = str(item.get(key, "") or "").strip()
            if new_val and new_val != (existing.get(key) or ""):
                fields[key] = new_val
        new_sched_raw = str(item.get("scheduled_at", "") or "").strip()
        if new_sched_raw:
            try:
                new_sched = normalize_scheduled_at(new_sched_raw)
            except SyncError as e:
                errors.append({"index": index, "external_task_id": existing.get("external_task_id"),
                               "kind": e.kind.value, "reason": f"变更后的计划时间非法：{e}"})
                return False
            if new_sched != (existing.get("scheduled_at") or ""):
                fields["scheduled_at"] = new_sched
        if not fields:
            # 仅 updated_at 推进但内容无变化：只刷新追溯时间戳，不计更新
            return False
        try:
            changed = self.repo.apply_external_content_update(
                existing["id"], fields, new_updated,
                reason="外部任务内容变更", source="api",
                external_task_id=existing.get("external_task_id"))
        except Exception as e:
            logger.error("外部任务内容更新异常（任务 %s 保留原内容）：%s", existing["id"], e)
            errors.append({"index": index, "external_task_id": existing.get("external_task_id"),
                           "kind": "update_error", "reason": f"内容更新异常：{e}"})
            return False
        if changed:
            # 快照同步刷新（失败不影响已更新任务）
            try:
                raw_json, redact_note = self._redacted_raw(item)
                meta = self.repo.get_external_meta(existing.get("external_task_id")) or {}
                meta.update({"task_id": existing["id"],
                             "external_task_id": existing.get("external_task_id"),
                             "title": fields.get("title", existing.get("title") or ""),
                             "wxid": existing.get("wxid"),
                             "group_name": fields.get("group_name", existing.get("group_name")),
                             "message": fields.get("message", existing.get("message")),
                             "scheduled_at": fields.get("scheduled_at", existing.get("scheduled_at")),
                             "status": str(item.get("status", "") or existing.get("external_status") or "pending"),
                             "source": "api",
                             "external_created_at": str(item.get("created_at", "") or "") or existing.get("external_created_at"),
                             "external_updated_at": new_updated,
                             "raw_json": raw_json, "redact_note": redact_note,
                             "synced_at": _business_now_str()})
                self.repo.upsert_external_meta(meta)
            except Exception as e:
                logger.error("内容变更后快照刷新失败（任务 %s 已更新，不影响同步）：%s", existing["id"], e)
        return changed

    def import_tasks(self, records, detailed: bool = False) -> dict:
        """校验、去重并入库。

        返回 {"inserted", "skipped", "skipped_wxid_mismatch", "skipped_wxid_empty"}：
        skipped 为兼容口径合计（重复/缺 ID/缺必填/wxid 不匹配/wxid 为空/节点未配置/
        节点修改中拒绝）；0.1.4 新增两个独立计数区分 wxid 不匹配与 wxid 为空。
        detailed=True 时额外返回 0.1.6 七项统计细分（fetched/skipped_duplicate/
        skipped_format/skipped_node_change）、failed 计数、逐条原因 errors 与
        simulated 标注。单条失败不丢批；同步失败不破坏已有任务。"""
        records = list(records)
        fetched = len(records)
        inserted, skipped, failed = 0, 0, 0
        skipped_wxid_mismatch, skipped_wxid_empty = 0, 0
        skipped_duplicate, skipped_format, skipped_node_change = 0, 0, 0
        # TP-API-001-R2：详情失败/客户任务/待处理入库细分计数（新增键，旧口径不变）
        skipped_detail_error, skipped_unsupported_type, inserted_paused = 0, 0, 0
        status_changes = 0
        updated = 0  # TP-API-001：外部任务内容变更更新数
        errors: list[dict] = []
        # 0.1.6：节点修改期间整批拒绝导入（不入库、不破坏已有任务）
        if self._node_change_locked():
            reason = "节点修改进行中，本批同步拒绝导入（修改完成后重新同步）"
            logger.warning("同步导入拒绝：%s（获取 %s 条）", reason, fetched)
            stats = {"inserted": 0, "skipped": fetched,
                     "skipped_wxid_mismatch": 0, "skipped_wxid_empty": 0}
            if not detailed:
                return stats
            return {**stats, "fetched": fetched, "failed": 0,
                    "skipped_duplicate": 0, "skipped_format": 0, "skipped_node_change": fetched,
                    "errors": [{"kind": "node_change", "reason": reason}],
                    "simulated": bool(self.adapter is None or self.adapter.simulated)}
        for index, item in enumerate(records):
            if not isinstance(item, dict):
                failed += 1
                errors.append({"index": index, "kind": SyncErrorKind.FORMAT.value, "reason": "记录不是字典"})
                continue
            external_id = str(item.get("external_task_id", "")).strip()
            if not external_id:
                skipped += 1
                skipped_format += 1
                errors.append({"index": index, "kind": SyncErrorKind.FORMAT.value, "reason": "缺少外部任务 ID，按规范拒绝"})
                continue
            # TP-API-001-R2（用户要求 3/4）：跨平台去重键 = platform:external_id。
            # hnwb 为原始平台，沿用无前缀键（既有记录/查询零迁移兼容）；
            # 其他平台（sxjob 等）一律加平台前缀——不同平台即使任务 ID 相同
            # 也绝不互相判重。平台来源与原始 ID 保留在快照 raw_json 供追溯。
            platform = str(item.get("platform") or "").strip().lower()
            dedup_key = external_id if platform in ("", "hnwb") else f"{platform}:{external_id}"
            # TP-API-001-R2 P0-1：详情获取失败的任务明确记录（任务 ID+原因），
            # 不入库、不伪造消息、不静默跳过；单条失败不影响整批（任务书 §二.6/7）。
            detail_error = item.get("detail_error")
            if isinstance(detail_error, dict) and detail_error:
                skipped += 1
                skipped_detail_error += 1
                reason = str(detail_error.get("reason") or detail_error.get("kind") or "未知原因")
                errors.append({"index": index, "external_task_id": external_id,
                               "kind": "detail_error",
                               "reason": f"任务 {external_id} 详情获取失败：{reason}"})
                continue
            # TP-API-001-R2 P0-2：type=2 客户任务第一版明确暂不支持——
            # 不入库（避免把客户标识当群 ID 误执行），明确记录原因（任务书 §三）。
            unsupported = str(item.get("unsupported") or "").strip()
            if unsupported:
                skipped += 1
                skipped_unsupported_type += 1
                errors.append({"index": index, "external_task_id": external_id,
                               "kind": "unsupported_type",
                               "reason": f"任务 {external_id}：客户任务（type=2）第一版暂不支持，"
                                         f"不导入（客户标识不能当作群 ID）"})
                continue
            existing = self.repo.find_external(dedup_key)
            if existing:
                skipped += 1
                skipped_duplicate += 1
                errors.append({"index": index, "external_task_id": external_id, "platform": platform,
                               "kind": SyncErrorKind.DUPLICATE.value, "reason": "外部任务 ID 已存在（同平台）"})
                # 0.1.6 §7：重复同步时处理外部状态变化（暂停/停止等）。
                # 条件落库：sending/needs_review/终态不打断（遵守发送保护）；
                # 状态同步异常保留原状态。去重语义不变，不重复入库。
                new_external = str(item.get("status", "") or "").strip().lower()
                if new_external and new_external != (existing.get("external_status") or ""):
                    try:
                        outcome = self.status_service.apply_external_status(
                            existing["id"], new_external, source="api",
                            reason="重复同步检测到外部状态变化")
                        if outcome.get("changed"):
                            status_changes += 1
                    except Exception as e:
                        logger.error("外部状态同步异常（任务 %s 保留原状态）：%s", existing["id"], e)
                # TP-API-001 §6：任务变更检测——外部 updated_at 推进且内容字段
                # 有变化时条件更新（sending/needs_review/终态保护，不打断发送）。
                # wxid 变更不更新执行归属：不匹配本机节点时按安全策略暂停。
                if self._apply_content_change(existing, item, index, errors):
                    updated += 1
                continue
            raw_wxid = item.get("wxid")
            # NULL/缺 key → 空串（不得把 None 转成字面量 "None" 参与匹配）
            # 0.1.6：外部标准字段透传（title/外部状态/外部创建更新时间）；
            # group_name 保留外部平台原始群名，不与默认 API 任务群名自动等同。
            external_status = str(item.get("status", "") or "pending").strip().lower() or "pending"
            local_status, status_note = self.status_service.initial_local_status(external_status)
            # TP-API-001-R2：适配器明确的安全暂停原因（未映射群/多群待确认/
            # 职位消息生成失败等）——入库为 paused 待处理，绝不进入调度领取集合。
            force_reason = str(item.get("force_paused_reason") or "").strip()
            if force_reason:
                # 仅 pending 会被强制 paused 待处理；终态/已暂停等映射结果不覆盖
                # （R2 待处理原因不得改变平台已完成/已取消任务的终态语义）。
                if local_status == "pending":
                    local_status = "paused"
                status_note = (f"{status_note}；{force_reason}" if status_note else force_reason)
            task = Task(external_task_id=dedup_key, wxid="" if raw_wxid is None else str(raw_wxid),
                        group_name=str(item.get("group_name", "")).strip(),
                        message=str(item.get("message", "")).strip(),
                        scheduled_at=str(item.get("scheduled_at", "")), source="api",
                        title=str(item.get("title", "") or "").strip(),
                        external_status=external_status, status=local_status,
                        external_created_at=str(item.get("created_at", "") or "") or None,
                        external_updated_at=str(item.get("updated_at", "") or "") or None,
                        synced_at=_business_now_str(),
                        sync_error=status_note or None)
            if local_status != "pending":
                # R2：非待执行状态（paused 待处理/completed/cancelled 终态等）
                # 允许群名/消息为空（原因已明确记录，不可调度，无执行风险）；
                # 计划时间可解析则归一，非法保留原值。仅 pending 保留严格格式校验。
                try:
                    task.scheduled_at = normalize_scheduled_at(task.scheduled_at)
                except SyncError:
                    pass
            else:
                if not task.group_name or not task.message:
                    skipped += 1
                    skipped_format += 1
                    errors.append({"index": index, "external_task_id": external_id,
                                   "kind": SyncErrorKind.FORMAT.value, "reason": "群名称或消息内容为空"})
                    continue
                try:
                    task.scheduled_at = normalize_scheduled_at(task.scheduled_at)
                except SyncError as e:
                    failed += 1
                    errors.append({"index": index, "external_task_id": external_id,
                                   "kind": e.kind.value, "reason": _sanitized_reason(e)})
                    continue
            # 0.1.4 P0-03：节点 wxid 严格过滤（在时间格式校验之后，保持既有错误分类顺序）。
            # 未配置/待确认 → 全部拒绝；空/NULL/纯空格 → 拒绝；不匹配 → 拒绝。绝不入库为可执行任务。
            ok, reason = self.node.validate_task_wxid(task.wxid)
            if not ok:
                skipped += 1
                node_state = self.node.get_node()["state"]
                if node_state != STATE_CONFIGURED or not self.node.get_node()["wxid"]:
                    errors.append({"index": index, "external_task_id": external_id,
                                   "kind": "node", "reason": reason})
                elif not normalize_wxid(task.wxid):
                    skipped_wxid_empty += 1
                    errors.append({"index": index, "external_task_id": external_id,
                                   "kind": "wxid_empty", "reason": reason})
                else:
                    skipped_wxid_mismatch += 1
                    errors.append({"index": index, "external_task_id": external_id,
                                   "kind": "wxid_mismatch", "reason": reason})
                continue
            try:
                new_id = self.repo.create(task)
            except sqlite3.IntegrityError:
                # 兜底：理论上 ON CONFLICT 已消化唯一冲突；若仍出现约束异常按重复跳过，
                # 不允许未处理异常从导入线程抛出（0.1.3 P0）
                new_id = None
            if new_id is None:
                skipped += 1
                skipped_duplicate += 1
                errors.append({"index": index, "external_task_id": external_id,
                               "kind": SyncErrorKind.DUPLICATE.value,
                               "reason": "外部任务 ID 已存在（并发去重）"})
                continue
            inserted += 1
            if local_status == "paused":
                inserted_paused += 1
            # 0.1.6：外部任务标准快照（追溯）+ 初始状态日志。快照失败不影响已入库任务。
            try:
                raw_json, redact_note = self._redacted_raw(item)
                self.repo.upsert_external_meta({
                    "task_id": new_id, "external_task_id": dedup_key, "title": task.title,
                    "wxid": task.wxid, "group_name": task.group_name, "message": task.message,
                    "scheduled_at": task.scheduled_at, "status": external_status, "source": "api",
                    "external_created_at": task.external_created_at,
                    "external_updated_at": task.external_updated_at,
                    "raw_json": raw_json, "redact_note": redact_note, "synced_at": task.synced_at})
                self.repo.add_sync_status_log(new_id, external_status, None, local_status,
                                              reason=status_note or "同步导入", source="api",
                                              external_task_id=dedup_key)
            except Exception as e:
                logger.error("外部任务快照/状态日志写入失败（任务 %s 已入库，不影响同步）：%s", new_id, e)
        logger.info("同步入库：fetched=%s inserted=%s skipped=%s（重复=%s 格式=%s wxid不匹配=%s wxid为空=%s）failed=%s",
                    fetched, inserted, skipped, skipped_duplicate, skipped_format,
                    skipped_wxid_mismatch, skipped_wxid_empty, failed)
        stats = {"inserted": inserted, "skipped": skipped,
                 "skipped_wxid_mismatch": skipped_wxid_mismatch, "skipped_wxid_empty": skipped_wxid_empty}
        if not detailed:
            return stats
        return {**stats, "fetched": fetched, "failed": failed,
                "skipped_duplicate": skipped_duplicate, "skipped_format": skipped_format,
                "skipped_node_change": skipped_node_change, "status_changes": status_changes,
                "updated": updated,
                # TP-API-001-R2 新增细分（旧键口径不变）：详情失败跳过/客户任务跳过/待处理入库
                "skipped_detail_error": skipped_detail_error,
                "skipped_unsupported_type": skipped_unsupported_type,
                "inserted_paused": inserted_paused,
                "errors": errors,
                "simulated": bool(self.adapter is None or self.adapter.simulated)}

    def sync_now(self) -> dict:
        """执行一次同步。未配置适配器时保持占位语义（不伪造真实连通）。

        0.1.6：服务层互斥——同一时间已有同步在跑时立即返回 busy 摘要，
        不排队不重复启动；结束后记录最近同步时间/结果/错误（不含 Key）。"""
        if self.adapter is None:
            raise NotImplementedError("真实 API 尚未配置：请提供平台 API 地址、鉴权方式、字段说明和示例响应；"
                                      "开发测试可注入 MockTaskAdapter 进行模拟同步")
        if not self._sync_lock.acquire(blocking=False):
            logger.info("同步互斥：已有同步任务进行中，本次跳过（不重复启动）")
            return {"inserted": 0, "skipped": 0, "skipped_wxid_mismatch": 0, "skipped_wxid_empty": 0,
                    "fetched": 0, "failed": 0, "skipped_duplicate": 0, "skipped_format": 0,
                    "skipped_node_change": 0, "errors": [], "busy": True,
                    "simulated": self.adapter.simulated}
        try:
            result = self._sync_now_locked()
        finally:
            self._sync_lock.release()
        try:
            error_text = None
            if result.get("failed"):
                from ..security_utils import sanitize_text
                error_text = sanitize_text("；".join(
                    str(e.get("reason", "")) for e in result.get("errors", [])[:3]))
            self.api_config.record_sync_result(result, error=error_text)
        except Exception as e:
            logger.error("记录最近同步结果失败（不影响同步本身）：%s", e)
        # TP-CALLBACK-001：同步完成后发布事件（busy 互斥跳过不发；失败发 failed）。
        # 事件负载只取计数与已脱敏错误摘要，不含原始报文。
        if self.events is not None and not result.get("busy"):
            summary = {k: result.get(k, 0) for k in
                       ("fetched", "inserted", "updated", "failed", "skipped",
                        "skipped_duplicate", "status_changes") if k in result}
            summary["simulated"] = bool(result.get("simulated"))
            if result.get("failed"):
                summary["errors"] = [{"kind": str(e.get("kind", "")),
                                      "reason": str(e.get("reason", ""))[:200]}
                                     for e in result.get("errors", [])[:3]]
                self._emit("task.sync.failed", summary)
            else:
                self._emit("task.sync.completed", summary)
        return result

    def _sync_now_locked(self) -> dict:
        # TP-API-001：支持增量的适配器（HTTP 模拟平台）按持久化游标拉取；
        # 旧 MockTaskAdapter 无 supports_incremental → 原样全量（行为零变化）。
        incremental = bool(getattr(self.adapter, "supports_incremental", False))
        cursor = None
        if incremental:
            try:
                cursor = self.api_config.get_config().get("incremental_cursor") or None
            except Exception:
                cursor = None
        try:
            if incremental:
                records = self.adapter.fetch_tasks(updated_since=cursor)
            else:
                records = self.adapter.fetch_tasks()
        except SyncError as e:
            logger.warning("同步失败：kind=%s reason=%s", e.kind.value, e)
            return {"inserted": 0, "skipped": 0, "skipped_wxid_mismatch": 0, "skipped_wxid_empty": 0,
                    "fetched": 0, "failed": 1, "skipped_duplicate": 0, "skipped_format": 0,
                    "skipped_node_change": 0,
                    "errors": [{"kind": e.kind.value, "reason": _sanitized_reason(e)}],
                    "simulated": self.adapter.simulated}
        except Exception as e:
            logger.error("同步拉取异常（fetch_tasks 抛出 %s）：%s", type(e).__name__, e)
            return {"inserted": 0, "skipped": 0, "skipped_wxid_mismatch": 0, "skipped_wxid_empty": 0,
                    "fetched": 0, "failed": 1, "skipped_duplicate": 0, "skipped_format": 0,
                    "skipped_node_change": 0,
                    "errors": [{"kind": SyncErrorKind.NETWORK.value, "reason": str(e)}],
                    "simulated": self.adapter.simulated}
        if not isinstance(records, list):
            logger.warning("同步失败：适配器返回数据不是列表")
            return {"inserted": 0, "skipped": 0, "skipped_wxid_mismatch": 0, "skipped_wxid_empty": 0,
                    "fetched": 0, "failed": 1, "skipped_duplicate": 0, "skipped_format": 0,
                    "skipped_node_change": 0,
                    "errors": [{"kind": SyncErrorKind.FORMAT.value, "reason": "适配器返回数据不是列表"}],
                    "simulated": self.adapter.simulated}
        result = self.import_tasks(records, detailed=True)
        # TP-API-001：HTTP 拉取成功即推进游标——单条格式/校验失败（failed 计数）
        # 不阻塞游标：坏数据不会因重拉变好，错误已逐条记录，重拉只会反复报同一条。
        # 整批拉取失败（SyncError）在上方提前返回，游标保留，下轮重拉同一窗口。
        # 例外：节点未配置/修改中整批拒绝导入时保留游标（任务尚未入库，
        # 推进游标会导致节点就绪后永久漏拉），配合去重保证不丢任务、不重复入库。
        node_blocked = bool(result.get("skipped_node_change")) or any(
            e.get("kind") in ("node", "node_change") for e in result.get("errors", []))
        if incremental and not node_blocked:
            new_cursor = getattr(self.adapter, "last_max_updated_at", None)
            if new_cursor:
                try:
                    self.api_config.set_incremental_cursor(new_cursor)
                except Exception as e:
                    logger.error("增量游标持久化失败（下轮将重拉，去重兜底）：%s", e)
        return result