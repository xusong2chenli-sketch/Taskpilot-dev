"""人工核验服务（0.1.5 P0：needs_review 流程闭环）。

语义（任务书 P0）：
- needs_review = 实际发送结果不确定（超时/崩溃/发送器异常/节点修改等待超时），
  不是普通 failed；不被调度器任何路径自动领取，绝不自动重发。
- 人工确认已发送 → simulated 终态（记成功，不再重发）；
- 人工确认未发送 → pending 重新入队（保留 retry_count，可再次执行）；
- 每次核验单事务完成：任务状态 + 执行记录终态 + 发送日志 + review_logs
  （时间/操作/结果/原因/操作者），任一失败整体回滚。
- 非 needs_review 状态一律拒绝核验操作（条件 UPDATE 防并发覆盖）。

状态区分（任务书要求）：
- failed：已确认失败（发送器明确返回失败/守卫拒绝/节点变更清扫），可重试语义保留；
- needs_review：结果不确定，等待人工；
- simulated：已确认成功（自动模拟成功或人工确认已发送）。
"""
import logging
from typing import Optional

from ..repository import TaskRepository

logger = logging.getLogger(__name__)

ACTION_CONFIRM_SENT = "confirm_sent"
ACTION_CONFIRM_NOT_SENT = "confirm_not_sent"

class ReviewService:
    """needs_review 任务的人工核验入口。UI 二次确认后调用本服务。"""

    def __init__(self, repo: TaskRepository):
        self.repo = repo

    # ---- 查询 ----

    def list_pending(self) -> list[dict]:
        """待核验任务清单（含最近执行时间与不确定原因），按更新时间排序。"""
        with self.repo.db.transaction() as c:
            rows = c.execute("""SELECT t.*,
                    (SELECT MAX(e.started_at) FROM send_executions e WHERE e.task_id=t.id) AS last_execution_at,
                    (SELECT e.id FROM send_executions e WHERE e.task_id=t.id
                     ORDER BY e.attempt DESC, e.id DESC LIMIT 1) AS last_execution_id
                FROM tasks t WHERE t.status='needs_review'
                ORDER BY t.updated_at, t.id""").fetchall()
        return [dict(r) for r in rows]

    def get_review_context(self, task_id: int) -> Optional[dict]:
        """单任务核验上下文：任务行 + 最近执行记录 + 核验历史。"""
        task = self.repo.get(task_id)
        if task is None:
            return None
        return {"task": task,
                "latest_execution": self.repo.latest_execution(task_id),
                "executions": self.repo.list_executions(task_id),
                "review_logs": self.repo.list_review_logs(task_id),
                "send_logs": self.repo.list_send_logs(task_id)}

    # ---- 核验操作（单事务原子） ----

    def confirm_sent(self, task_id: int, reason: str, operator: str = "user") -> bool:
        """人工确认已发送：needs_review → simulated 终态，记成功，不再重发。

        reason 必填（核验依据，如"已在企业微信客户端看到该消息"）。
        条件 UPDATE 防并发：任务已被其他核验/流程处理时返回 False。"""
        reason = (reason or "").strip()
        if not reason:
            raise ValueError("确认已发送必须填写核验原因（将写入核验日志）")
        with self.repo.db.transaction() as c:
            cur = c.execute("""UPDATE tasks SET status='simulated', review_reason=NULL,
                    next_retry_at=NULL, claimed_at=NULL, updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND status='needs_review'""", (task_id,))
            if cur.rowcount == 0:
                return False
            detail = f"[人工核验] 确认已发送，记录成功，不再重发。原因：{reason}"
            execution_id = self._close_execution(c, task_id, "succeeded", detail, success=True)
            external_id = self._external_id(c, task_id)
            c.execute("""INSERT INTO send_logs(task_id,success,detail,simulated,attempt,execution_id,external_task_id)
                VALUES(?,?,?,?,?,?,?)""",
                      (task_id, 1, detail, 1, self._attempt(c, task_id), execution_id, external_id))
            c.execute("""INSERT INTO review_logs(task_id,execution_id,action,reason,result,operator)
                VALUES(?,?,?,?,?,?)""",
                      (task_id, execution_id, ACTION_CONFIRM_SENT, reason,
                       "simulated（确认成功，不重发）", operator))
        logger.info("任务 %s 人工核验：确认已发送 → simulated（原因：%s）", task_id, reason)
        return True

    def confirm_not_sent(self, task_id: int, reason: str, operator: str = "user") -> bool:
        """人工确认未发送：needs_review → pending 重新入队（保留 retry_count）。

        reason 必填（核验依据，如"已在企业微信客户端确认无该消息"）。
        重新入队后按正常调度执行；wxid 仍须与当前节点精确匹配才会被授权发送。"""
        reason = (reason or "").strip()
        if not reason:
            raise ValueError("确认未发送必须填写核验原因（将写入核验日志）")
        with self.repo.db.transaction() as c:
            cur = c.execute("""UPDATE tasks SET status='pending', review_reason=NULL,
                    next_retry_at=NULL, claimed_at=NULL, updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND status='needs_review'""", (task_id,))
            if cur.rowcount == 0:
                return False
            detail = f"[人工核验] 确认未发送，重新入队等待执行。原因：{reason}"
            execution_id = self._close_execution(c, task_id, "failed", detail, success=False)
            external_id = self._external_id(c, task_id)
            c.execute("""INSERT INTO send_logs(task_id,success,detail,simulated,attempt,execution_id,external_task_id)
                VALUES(?,?,?,?,?,?,?)""",
                      (task_id, 0, detail, 1, self._attempt(c, task_id), execution_id, external_id))
            c.execute("""INSERT INTO review_logs(task_id,execution_id,action,reason,result,operator)
                VALUES(?,?,?,?,?,?)""",
                      (task_id, execution_id, ACTION_CONFIRM_NOT_SENT, reason,
                       "pending（确认未发送，重新入队）", operator))
        logger.info("任务 %s 人工核验：确认未发送 → pending 重新入队（原因：%s）", task_id, reason)
        return True

    # ---- 内部辅助（调用方保证 conn 在事务中） ----

    @staticmethod
    def _external_id(conn, task_id: int) -> Optional[str]:
        row = conn.execute("SELECT external_task_id FROM tasks WHERE id=?", (task_id,)).fetchone()
        return row["external_task_id"] if row else None

    @staticmethod
    def _attempt(conn, task_id: int) -> int:
        row = conn.execute("SELECT retry_count FROM tasks WHERE id=?", (task_id,)).fetchone()
        return (row["retry_count"] or 0) + 1 if row else 1

    @staticmethod
    def _close_execution(conn, task_id: int, status: str, detail: str, success: bool) -> Optional[int]:
        """把该任务最近的 needs_review/在途执行记录置为核验终态，返回执行记录 ID。"""
        row = conn.execute("""SELECT id FROM send_executions WHERE task_id=?
            ORDER BY attempt DESC, id DESC LIMIT 1""", (task_id,)).fetchone()
        if row is None:
            return None
        conn.execute("""UPDATE send_executions SET status=?, detail=?, simulated=?,
                finished_at=CURRENT_TIMESTAMP WHERE id=?""",
                     (status, detail, 1 if success else 0, row["id"]))
        # 防御：核验时仍残留的活跃租约一并释放（正常路径恢复扫描已释放）
        conn.execute("""UPDATE send_leases SET released_at=CURRENT_TIMESTAMP,
            release_reason='closed_by_review' WHERE task_id=? AND released_at IS NULL""", (task_id,))
        return int(row["id"])