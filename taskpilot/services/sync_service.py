"""API 同步模块（0.1.1）。

真实性说明：外部业务平台 API 资料尚未提供，本模块只包含：
- TaskSourceAdapter 抽象适配器接口（真实平台接入时实现 fetch_tasks 即可替换）；
- MockTaskAdapter 模拟数据源（明确标注模拟，不代表真实连通）；
- 错误分类、字段校验、去重与入库统计。
不得据此声称已接通外部业务平台。
"""
import logging
import sqlite3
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

class SyncService:
    """外部平台同步入口。默认不配置适配器：sync_now() 保持占位语义；
    注入 MockTaskAdapter 时执行的是明确标注的模拟同步。"""

    def __init__(self, repo: TaskRepository, adapter: Optional[TaskSourceAdapter] = None,
                 node_service: Optional[NodeService] = None):
        self.repo = repo
        self.adapter = adapter
        # 0.1.4 单机单节点：同步导入必须与本机唯一节点 wxid 精确匹配（P0-03）
        self.node = node_service or NodeService(repo.db)

    def import_tasks(self, records, detailed: bool = False) -> dict:
        """校验、去重并入库。

        返回 {"inserted", "skipped", "skipped_wxid_mismatch", "skipped_wxid_empty"}：
        skipped 为兼容口径合计（重复/缺 ID/缺必填/wxid 不匹配/wxid 为空/节点未配置）；
        0.1.4 新增两个独立计数区分 wxid 不匹配与 wxid 为空（均计入 skipped，不算成功导入）。
        detailed=True 时额外返回 failed 计数、逐条失败原因 errors 与 simulated 标注。"""
        inserted, skipped, failed = 0, 0, 0
        skipped_wxid_mismatch, skipped_wxid_empty = 0, 0
        errors: list[dict] = []
        for index, item in enumerate(records):
            if not isinstance(item, dict):
                failed += 1
                errors.append({"index": index, "kind": SyncErrorKind.FORMAT.value, "reason": "记录不是字典"})
                continue
            external_id = str(item.get("external_task_id", "")).strip()
            if not external_id:
                skipped += 1
                errors.append({"index": index, "kind": SyncErrorKind.FORMAT.value, "reason": "缺少外部任务 ID，按规范拒绝"})
                continue
            if self.repo.find_external(external_id):
                skipped += 1
                errors.append({"index": index, "external_task_id": external_id,
                               "kind": SyncErrorKind.DUPLICATE.value, "reason": "外部任务 ID 已存在"})
                continue
            raw_wxid = item.get("wxid")
            # NULL/缺 key → 空串（不得把 None 转成字面量 "None" 参与匹配）
            task = Task(external_task_id=external_id, wxid="" if raw_wxid is None else str(raw_wxid),
                        group_name=str(item.get("group_name", "")).strip(),
                        message=str(item.get("message", "")).strip(),
                        scheduled_at=str(item.get("scheduled_at", "")), source="api")
            if not task.group_name or not task.message:
                skipped += 1
                errors.append({"index": index, "external_task_id": external_id,
                               "kind": SyncErrorKind.FORMAT.value, "reason": "群名称或消息内容为空"})
                continue
            try:
                task.scheduled_at = normalize_scheduled_at(task.scheduled_at)
            except SyncError as e:
                failed += 1
                errors.append({"index": index, "external_task_id": external_id, "kind": e.kind.value, "reason": str(e)})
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
                errors.append({"index": index, "external_task_id": external_id,
                               "kind": SyncErrorKind.DUPLICATE.value,
                               "reason": "外部任务 ID 已存在（并发去重）"})
                continue
            inserted += 1
        logger.info("同步入库：inserted=%s skipped=%s（wxid不匹配=%s wxid为空=%s）failed=%s",
                    inserted, skipped, skipped_wxid_mismatch, skipped_wxid_empty, failed)
        stats = {"inserted": inserted, "skipped": skipped,
                 "skipped_wxid_mismatch": skipped_wxid_mismatch, "skipped_wxid_empty": skipped_wxid_empty}
        if not detailed:
            return stats
        return {**stats, "failed": failed, "errors": errors,
                "simulated": bool(self.adapter is None or self.adapter.simulated)}

    def sync_now(self) -> dict:
        """执行一次同步。未配置适配器时保持占位语义（不伪造真实连通）。"""
        if self.adapter is None:
            raise NotImplementedError("真实 API 尚未配置：请提供平台 API 地址、鉴权方式、字段说明和示例响应；"
                                      "开发测试可注入 MockTaskAdapter 进行模拟同步")
        try:
            records = self.adapter.fetch_tasks()
        except SyncError as e:
            logger.warning("同步失败：kind=%s reason=%s", e.kind.value, e)
            return {"inserted": 0, "skipped": 0, "skipped_wxid_mismatch": 0, "skipped_wxid_empty": 0,
                    "failed": 1, "errors": [{"kind": e.kind.value, "reason": str(e)}],
                    "simulated": self.adapter.simulated}
        if not isinstance(records, list):
            logger.warning("同步失败：适配器返回数据不是列表")
            return {"inserted": 0, "skipped": 0, "skipped_wxid_mismatch": 0, "skipped_wxid_empty": 0,
                    "failed": 1, "errors": [{"kind": SyncErrorKind.FORMAT.value, "reason": "适配器返回数据不是列表"}],
                    "simulated": self.adapter.simulated}
        return self.import_tasks(records, detailed=True)