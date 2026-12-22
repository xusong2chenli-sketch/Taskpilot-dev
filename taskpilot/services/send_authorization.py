"""统一发送授权服务（0.1.5 P0：节点变更与发送竞态、幂等保护基础）。

设计要点：
- 发送开始必须先取得授权：单事务内检查节点修改锁、节点状态与 wxid 精确匹配，
  读取节点配置快照与版本标识，创建唯一执行记录（send_executions）与授权租约
  （send_leases）。SQLite 写锁使授权事务与节点修改事务串行化——
  节点修改不可能插入"校验通过→实际发送"之间绕过保护。
- 幂等：UNIQUE(task_id, attempt) 保证同一任务同一执行序号只产生一次授权；
  部分唯一索引保证同一任务同时至多一个在途执行（authorized/sending）。
  执行序号在授权事务内按该任务已有执行记录独立递增（MAX(attempt)+1），
  与重试计数 retry_count 解耦：人工核验确认未发送重新入队后再次授权
  得到全新执行序号，不会撞唯一约束导致任务无法再次执行（复审 P0-1）。
  idempotency_key = external_task_id + "#" + attempt，供真实发送适配器
  向平台做幂等确认（见 sender.IdempotentSenderAdapter）。
- 节点修改协调：change_node 先加 node_change_lock（此后授权一律拒绝新发送），
  再等待活跃租约清零（在途任务安全完成）；等待超时仍未完成的在途任务
  转 needs_review（结果不确定，宁可人工核验不冒险重发），随后才提交变更。
- 异常安全：发送抛异常/终态写入失败时释放租约（release_abandoned）；
  程序崩溃遗留的活跃租约与 sending 任务由恢复扫描接管为 needs_review。

边界声明：本轮为本地幂等保护基础 + 模拟发送。鼠标键盘模拟/真实企业微信
发送无法保证端到端 exactly-once：发送成功后、记录成功前崩溃，结果仍不确定，
一律进入 needs_review 等待人工核验，绝不自动重发。
"""
import json
import logging
import sqlite3
import time
from datetime import datetime, timedelta
from typing import Optional

from ..database import Database
from ..migrations import NODE_CONFIG_KEY, NODE_CHANGE_LOCK_KEY

logger = logging.getLogger(__name__)

_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"

def _now_str() -> str:
    return datetime.now().strftime(_TIME_FORMAT)

class SendAuthorizationService:
    """发送授权/租约的唯一入口。调度器与节点服务共用，禁止绕过本服务直写租约。"""

    def __init__(self, db: Database, lease_wait_seconds: float = 10.0,
                 poll_interval: float = 0.05):
        self.db = db
        self.lease_wait_seconds = lease_wait_seconds
        self.poll_interval = poll_interval

    # ---- 授权 ----

    def authorize(self, task_id: int, claim_token: str,
                  wxid: str) -> tuple[bool, str, Optional[dict]]:
        """为已认领任务申请发送授权。返回 (ok, reason, grant)。

        grant = {execution_id, lease_id, node_wxid, node_version, idempotency_key, attempt}。
        执行序号 attempt 由本方法在事务内独立分配（该任务 MAX(attempt)+1），
        调用方不得外部指定：避免核验重新入队后沿用旧序号撞 UNIQUE(task_id,attempt)
        导致任务永久无法再次授权（复审 P0-1）。
        单事务完成：修改锁检查→节点快照校验→执行记录 INSERT（唯一约束防重）
        →租约 INSERT。任何一步失败整体回滚，不产生半授权状态。
        """
        task_wxid = (wxid or "").strip()
        with self.db.transaction() as c:
            if c.execute("SELECT 1 FROM app_settings WHERE key=?",
                         (NODE_CHANGE_LOCK_KEY,)).fetchone() is not None:
                return False, "节点修改进行中，禁止启动新的发送（并发协调保护）", None
            row = c.execute("SELECT value FROM app_settings WHERE key=?",
                            (NODE_CONFIG_KEY,)).fetchone()
            if row is None:
                return False, "本机未配置节点 wxid，禁止发送", None
            try:
                node = json.loads(row["value"])
            except (ValueError, TypeError):
                return False, "节点配置损坏，禁止发送", None
            if node.get("state") != "configured" or not node.get("wxid"):
                return False, f"节点状态={node.get('state')}，禁止发送", None
            if not task_wxid:
                return False, "任务 wxid 为空，禁止发送（单机单节点规则）", None
            if task_wxid != node["wxid"]:
                return False, (f"任务 wxid 与本机节点不一致：任务={task_wxid}，"
                               f"节点={node['wxid']}（精确匹配，拒绝）"), None
            version = int(node.get("version") or 1)
            task_row = c.execute("SELECT external_task_id FROM tasks WHERE id=?",
                                 (task_id,)).fetchone()
            external_id = task_row["external_task_id"] if task_row else None
            # 独立递增执行序号（复审 P0-1）：事务内读取该任务历史最大执行序号+1。
            # SQLite 写锁使并发授权串行分配；UNIQUE(task_id,attempt) 兜底防重。
            # 不使用 retry_count+1：核验确认未发送重新入队保留重试计数，
            # 沿用旧序号会撞唯一约束使任务无法再次授权。
            attempt = int(c.execute("SELECT COALESCE(MAX(attempt),0)+1 AS next_attempt "
                                    "FROM send_executions WHERE task_id=?",
                                    (task_id,)).fetchone()["next_attempt"])
            idem_key = f"{external_id or f'task-{task_id}'}#{attempt}"
            try:
                cur = c.execute("""INSERT INTO send_executions
                    (task_id,external_task_id,attempt,node_wxid,node_version,claim_token,
                     idempotency_key,status,started_at)
                    VALUES(?,?,?,?,?,?,?,'authorized',?)""",
                                (task_id, external_id, attempt, node["wxid"], version,
                                 claim_token, idem_key, _now_str()))
            except sqlite3.IntegrityError:
                # UNIQUE(task_id,attempt) 或在途唯一索引冲突：重复调度不产生重复授权
                return False, f"任务 {task_id} 第 {attempt} 次执行已有授权/在途记录（幂等防重，拒绝重复授权）", None
            execution_id = int(cur.lastrowid)
            cur = c.execute("""INSERT INTO send_leases
                (task_id,execution_id,node_wxid,node_version,acquired_at)
                VALUES(?,?,?,?,?)""",
                            (task_id, execution_id, node["wxid"], version, _now_str()))
            lease_id = int(cur.lastrowid)
        grant = {"execution_id": execution_id, "lease_id": lease_id,
                 "node_wxid": node["wxid"], "node_version": version,
                 "idempotency_key": idem_key, "attempt": attempt}
        return True, "", grant

    def mark_sending(self, execution_id: int) -> None:
        """授权后、实际调用发送器前，把执行记录置为 sending（仍在途）。"""
        with self.db.transaction() as c:
            c.execute("UPDATE send_executions SET status='sending' WHERE id=? AND status='authorized'",
                      (execution_id,))

    # ---- 释放与异常安全 ----

    def release_abandoned(self, execution_id: int, lease_id: int, reason: str) -> bool:
        """发送异常/终态写入失败后的兜底释放：仅当执行仍在途时置 aborted 并释放租约。

        已被 finalize/恢复接管处理过的记录不会被覆盖（条件更新）。"""
        with self.db.transaction() as c:
            cur = c.execute("""UPDATE send_executions SET status='aborted', detail=?,
                    finished_at=CURRENT_TIMESTAMP
                WHERE id=? AND status IN ('authorized','sending')""", (reason, execution_id))
            c.execute("""UPDATE send_leases SET released_at=CURRENT_TIMESTAMP, release_reason=?
                WHERE id=? AND released_at IS NULL""", (reason, lease_id))
            return cur.rowcount > 0

    def release_task_inflight(self, task_id: int, reason: str) -> None:
        """认领失败/预检失败等未获授权路径：清理该任务可能遗留的在途记录与租约。"""
        with self.db.transaction() as c:
            c.execute("""UPDATE send_executions SET status='aborted', detail=?,
                    finished_at=CURRENT_TIMESTAMP
                WHERE task_id=? AND status IN ('authorized','sending')""", (reason, task_id))
            c.execute("""UPDATE send_leases SET released_at=CURRENT_TIMESTAMP, release_reason=?
                WHERE task_id=? AND released_at IS NULL""", (reason, task_id))

    # ---- 节点修改协调 ----

    def wait_leases_drained(self, wait_seconds: Optional[float] = None) -> bool:
        """等待活跃租约清零（在途发送安全完成）。超时返回 False。"""
        wait = self.lease_wait_seconds if wait_seconds is None else wait_seconds
        deadline = time.monotonic() + max(0.0, wait)
        while True:
            with self.db.transaction() as c:
                n = c.execute("SELECT COUNT(*) AS n FROM send_leases WHERE released_at IS NULL").fetchone()["n"]
            if n == 0:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(self.poll_interval)

    def abort_inflight_to_review(self, reason: str) -> int:
        """把仍在途（持有活跃租约）的任务转 needs_review：结果不确定，等待人工核验。

        单事务逐任务：条件 UPDATE tasks（仅 sending）→执行记录 needs_review→
        租约释放（aborted）→恢复日志。返回转换数量。绝不自动重新入队。
        """
        converted = 0
        with self.db.transaction() as c:
            rows = c.execute("""SELECT t.id, t.claimed_at FROM tasks t
                JOIN send_leases l ON l.task_id=t.id AND l.released_at IS NULL
                WHERE t.status='sending'""").fetchall()
            for r in rows:
                cur = c.execute("""UPDATE tasks SET status='needs_review', review_reason=?,
                        last_error=?, next_retry_at=NULL, claimed_at=NULL, updated_at=CURRENT_TIMESTAMP
                    WHERE id=? AND status='sending'""", (reason, reason, r["id"]))
                if cur.rowcount == 0:
                    continue
                c.execute("""UPDATE send_executions SET status='needs_review', detail=?,
                        finished_at=CURRENT_TIMESTAMP
                    WHERE task_id=? AND status IN ('authorized','sending')""", (reason, r["id"]))
                c.execute("""UPDATE send_leases SET released_at=CURRENT_TIMESTAMP,
                    release_reason='aborted_node_change' WHERE task_id=? AND released_at IS NULL""",
                          (r["id"],))
                c.execute("""INSERT INTO send_logs(task_id,success,detail,simulated,attempt)
                    SELECT ?,0,?,1,COALESCE(retry_count,0)+1 FROM tasks WHERE id=?""",
                          (r["id"], reason, r["id"]))
                converted += 1
        if converted:
            logger.warning("在途发送转人工核验：%s 条（原因：%s）", converted, reason)
        return converted

    # ---- 崩溃遗留清理 ----

    def cleanup_stale_lock(self, now_dt: datetime, timeout_seconds: int) -> bool:
        """清除崩溃遗留的节点修改锁（started_at 超过认领超时阈值）。

        修改锁只在 change_node 进程内短暂持有；超时仍在说明持有方已崩溃。
        清除后调度恢复扫描会把遗留 sending 任务转 needs_review，安全。"""
        cutoff = (now_dt - timedelta(seconds=timeout_seconds)).strftime(_TIME_FORMAT)
        with self.db.transaction() as c:
            row = c.execute("SELECT value FROM app_settings WHERE key=?",
                            (NODE_CHANGE_LOCK_KEY,)).fetchone()
            if row is None:
                return False
            try:
                started = json.loads(row["value"]).get("started_at") or ""
            except (ValueError, TypeError):
                started = ""
            if started and started >= cutoff:
                return False  # 锁仍在有效持有期内，可能是另一实例正在修改
            c.execute("DELETE FROM app_settings WHERE key=?", (NODE_CHANGE_LOCK_KEY,))
        logger.warning("清除崩溃遗留的节点修改锁（持有超时），恢复调度")
        return True