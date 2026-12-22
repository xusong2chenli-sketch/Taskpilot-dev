"""外部任务状态映射框架（0.1.6 TP-016 §7，P1）。

外部平台状态 → TaskPilot 本地状态的映射层。真实平台的状态字段名、状态值
与查询接口尚未提供（无 API 文档），本框架只定义 TaskPilot 自己的标准状态
约定与保守处理策略，不得据此声称已对接真实平台状态接口。

标准外部状态（预留）：pending / paused / stopped / completed / cancelled。

保守策略（与既有发送保护机制一致）：
- paused/stopped：仅非 sending 的可恢复任务置为对应本地状态；调度器只领取
  pending/retry_wait，paused/stopped 天然不再启动新发送。
- completed/cancelled：终态语义，非 sending 任务置为对应本地状态。
- sending（在途发送）：一律不修改任务状态——不能靠改数据库假装发送已停止，
  遵守 0.1.5 发送保护（租约/心跳/fencing），只记录日志等待安全结束或人工核验。
- needs_review / 本地终态（simulated/failed）：不覆盖，只记录日志。
- 未知外部状态：不执行——本地置 paused（不可调度），记录异常日志。
- 状态同步异常：保留任务原状态，记录错误，不清空任务。
"""
import logging
from typing import Optional

from ..repository import TaskRepository

logger = logging.getLogger(__name__)

# 标准外部状态 → 本地状态（本地新增 paused/stopped/completed/cancelled，
# 均不在调度领取集合 pending/retry_wait 内，天然禁止启动新发送）
EXTERNAL_TO_LOCAL = {
    "pending": "pending",
    "paused": "paused",
    "stopped": "stopped",
    "completed": "completed",
    "cancelled": "cancelled",
}
KNOWN_EXTERNAL_STATUSES = frozenset(EXTERNAL_TO_LOCAL)
# 未知外部状态的安全落点：暂停（不可调度），等待人工/平台澄清
UNKNOWN_STATUS_LOCAL = "paused"

class ExternalStatusService:
    def __init__(self, repo: TaskRepository):
        self.repo = repo

    @staticmethod
    def normalize_external_status(value) -> str:
        return str(value or "").strip().lower()

    def map_status(self, external_status) -> tuple[str, bool]:
        """返回 (本地状态, 是否已知状态)。未知状态安全落点 paused。"""
        norm = self.normalize_external_status(external_status)
        if norm in EXTERNAL_TO_LOCAL:
            return EXTERNAL_TO_LOCAL[norm], True
        return UNKNOWN_STATUS_LOCAL, False

    def initial_local_status(self, external_status) -> tuple[str, str]:
        """新导入任务的初始本地状态与说明（导入时用，任务尚未入库）。

        已知状态按映射；未知状态 → paused + 异常说明（不执行）。"""
        norm = self.normalize_external_status(external_status) or "pending"
        local, known = self.map_status(norm)
        if known:
            return local, ""
        return local, f"未知外部状态 {norm!r}：按安全策略暂停，不执行，等待澄清"

    def apply_external_status(self, task_id: int, external_status, source: str = "api",
                              reason: str = "") -> dict:
        """把外部状态同步到已入库任务（单事务条件更新 + 状态变化日志）。

        返回 {"changed", "from_status", "to_status", "external_status", "known", "reason"}。
        sending/needs_review/终态任务不改状态只记日志（保守阻断）。
        任务不存在或落库异常：保留原状态，返回 changed=False 并记录错误。"""
        norm = self.normalize_external_status(external_status)
        local, known = self.map_status(norm)
        task = self.repo.get(task_id)
        if task is None:
            logger.warning("外部状态同步：任务 %s 不存在，忽略（状态 %r）", task_id, norm)
            return {"changed": False, "from_status": None, "to_status": None,
                    "external_status": norm, "known": known, "reason": "任务不存在"}
        from_status = task["status"]
        if not known:
            reason = reason or f"未知外部状态 {norm!r}：按安全策略暂停，不执行"
        elif not reason:
            reason = f"外部平台状态同步：{norm}"
        try:
            changed = self.repo.apply_external_status(
                task_id, local, norm, reason=reason, source=source,
                external_task_id=task.get("external_task_id"))
        except Exception as e:  # 状态同步失败：保留原状态，不得错误清空任务
            logger.error("外部状态同步失败（任务 %s 保留原状态 %s）：%s", task_id, from_status, e)
            return {"changed": False, "from_status": from_status, "to_status": from_status,
                    "external_status": norm, "known": known, "reason": f"状态同步异常：{e}"}
        to_status = local if changed else from_status
        if changed:
            logger.info("外部状态同步：任务 %s %s→%s（外部状态 %s，来源 %s）",
                        task_id, from_status, to_status, norm, source)
        else:
            logger.info("外部状态同步：任务 %s 保持 %s（外部状态 %s；在途发送/终态保护，不打断）",
                        task_id, from_status, norm)
        return {"changed": changed, "from_status": from_status, "to_status": to_status,
                "external_status": norm, "known": known, "reason": reason}

    def list_status_logs(self, task_id: Optional[int] = None) -> list[dict]:
        return self.repo.list_sync_status_logs(task_id)