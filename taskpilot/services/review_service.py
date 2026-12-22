"""人工核验服务（0.1.5 P0：needs_review 流程闭环）。

语义（任务书 P0）：
- needs_review = 实际发送结果不确定（超时/崩溃/发送器异常/节点修改等待超时），
  不是普通 failed；不被调度器任何路径自动领取，绝不自动重发。
- 人工确认已发送 → simulated 终态（记成功，不再重发）；
- 人工确认未发送 → pending 重新入队（保留 retry_count，可再次执行）；
- 每次核验单事务完成：任务状态 + 执行记录终态 + 发送日志 + review_logs
  （时间/操作/结果/原因/操作者），任一失败整体回滚。
- 非 needs_review 状态一律拒绝核验操作（条件 UPDATE 防并发覆盖）。
- TP-015-FIX01 P0-2：人工核验不得绕过仍然有效的执行保护——确认未发送
  （重新入队）与确认已发送（置终态）都要求该任务无"心跳仍新鲜"的活跃租约
  （原执行者仍可能运行）。执行者存活时拒绝核验，任务保持 needs_review 与
  执行保护；只有执行者正常完成、已确认停止或失联（租约已释放/心跳陈旧）
  后才放行。无法确认旧执行者停止时宁可停留人工核验，不冒险重发。

状态区分（任务书要求）：
- failed：已确认失败（发送器明确返回失败/守卫拒绝/节点变更清扫），可重试语义保留；
- needs_review：结果不确定，等待人工；
- simulated：已确认成功（自动模拟成功或人工确认已发送）。
"""
import logging
from datetime import datetime, timedelta
from typing import Optional

from ..repository import TaskRepository
from .send_authorization import SendAuthorizationService
from .settings_service import SettingsService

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
            self._reject_if_executor_alive(c, task_id, "确认已发送")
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
            self._reject_if_executor_alive(c, task_id, "确认未发送并重新入队")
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

    def _reject_if_executor_alive(self, conn, task_id: int, action_label: str) -> None:
        """TP-015-FIX01 P0-2：执行者仍可能运行时拒绝核验（不得绕过执行保护）。

        活跃租约心跳仍在认领超时阈值内 = 原发送执行者存活（可能正在长耗时
        真实发送，随时可能把消息发出去）。此时任何核验放行都可能造成重复
        发送：确认未发送会重新入队启动新发送；确认已发送会置终态并关闭
        执行记录。一律拒绝，任务保持 needs_review 与执行保护不变。
        无活跃租约（正常完成/已确认停止/失联被接管）或心跳陈旧（执行者
        失联）才放行。检查与核验 UPDATE 同一事务，SQLite 写锁防并发绕过。"""
        auth = SendAuthorizationService(self.repo.db)
        timeout = SettingsService(self.repo).get_claim_timeout()
        from ..time_utils import business_now
        if auth.lease_alive(conn, task_id, business_now().replace(tzinfo=None), timeout):
            raise ValueError(
                f"任务 {task_id} 的原发送执行者仍存活（租约心跳未失联），"
                f"不能执行「{action_label}」：执行者可能仍在发送，此时放行可能"
                "造成重复发送。任务保持待核验与执行保护；请等待执行者正常完成"
                "或失联（心跳超过认领超时阈值）后再核验。")

    @staticmethod
    def _attempt(conn, task_id: int) -> int:
        """核验日志的执行序号：取被关闭执行记录的真实 attempt（TP-015-FIX01）。

        执行序号与 retry_count 解耦（复审 P0-1），核验日志不得再用
        retry_count+1 伪造序号；无任何执行记录时回退 1。"""
        row = conn.execute("""SELECT attempt FROM send_executions WHERE task_id=?
            ORDER BY attempt DESC, id DESC LIMIT 1""", (task_id,)).fetchone()
        return int(row["attempt"]) if row else 1

    def _close_execution(self, conn, task_id: int, status: str, detail: str,
                         success: bool) -> Optional[int]:
        """把该任务最近的 needs_review/在途执行记录置为核验终态，返回执行记录 ID。

        TP-015-FIX01 P0-2：只释放"心跳已失联"的残留租约（执行者崩溃/失联，
        正常路径恢复扫描已释放，此处兜底）。心跳仍新鲜的租约绝不释放——
        执行者可能仍在运行，释放保护等于允许重复发送；该租约留给执行者
        自行 finalize，或心跳失联后由恢复扫描接管。"""
        row = conn.execute("""SELECT id FROM send_executions WHERE task_id=?
            ORDER BY attempt DESC, id DESC LIMIT 1""", (task_id,)).fetchone()
        if row is None:
            return None
        conn.execute("""UPDATE send_executions SET status=?, detail=?, simulated=?,
                finished_at=CURRENT_TIMESTAMP WHERE id=?""",
                     (status, detail, 1 if success else 0, row["id"]))
        timeout = SettingsService(self.repo).get_claim_timeout()
        from ..time_utils import business_now
        cutoff = (business_now().replace(tzinfo=None)
                  - timedelta(seconds=timeout)).strftime("%Y-%m-%dT%H:%M:%S")
        conn.execute("""UPDATE send_leases SET released_at=CURRENT_TIMESTAMP,
            release_reason='closed_by_review' WHERE task_id=? AND released_at IS NULL
            AND (heartbeat_at IS NULL OR heartbeat_at < ?)""", (task_id, cutoff))
        return int(row["id"])