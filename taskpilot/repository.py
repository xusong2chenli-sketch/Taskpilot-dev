from typing import Optional
from .database import Database
from .models import Task

def _escape_like(keyword: str) -> str:
    """LIKE 模糊搜索转义：用户输入的 % _ \\ 按字面匹配。"""
    return keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

# ---- TP-UI-003：平台来源归类（零迁移） ----
# tasks 表无 platform 列：平台编码在 external_task_id 去重键前缀
# （sync_service：hnwb/旧记录无前缀，其他平台 "{platform}:{id}"）。
PLATFORM_PREFIXES = ("hnwb", "sxjob")

def platform_of_external_id(external_id) -> str:
    """从去重键解析平台来源：'sxjob:123'→sxjob；无前缀→hnwb（旧记录兼容口径）；
    空/None→manual（手工任务）。未知前缀原样返回（不猜值）。"""
    text = str(external_id or "").strip()
    if not text:
        return "manual"
    head, sep, _ = text.partition(":")
    if sep and head in PLATFORM_PREFIXES:
        return head
    if sep:
        return head
    return "hnwb"

class TaskRepository:
    def __init__(self, db: Database): self.db = db

    def create(self, task: Task) -> Optional[int]:
        """原子去重插入（0.1.3）：ON CONFLICT(external_task_id) DO NOTHING 只豁免
        外部任务 ID 的唯一约束冲突（并发重复返回 None），其他约束错误仍正常抛出，
        不使用 INSERT OR IGNORE 以免掩盖数据错误。"""
        with self.db.transaction() as c:
            cur = c.execute("""INSERT INTO tasks(external_task_id,wxid,group_name,message,scheduled_at,status,source,
                    title,external_status,external_created_at,external_updated_at,synced_at,sync_error)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(external_task_id) DO NOTHING""",
                (task.external_task_id,task.wxid,task.group_name,task.message,task.scheduled_at,task.status,task.source,
                 task.title,task.external_status,task.external_created_at,task.external_updated_at,task.synced_at,task.sync_error))
            return int(cur.lastrowid) if cur.rowcount > 0 else None

    def update(self, task: Task) -> bool:
        """0.1.3：sending（执行中）任务禁止编辑——WHERE 条件保护，返回是否更新成功。"""
        if task.id is None: raise ValueError("更新任务必须提供 id")
        with self.db.transaction() as c:
            cur = c.execute("""UPDATE tasks SET wxid=?,group_name=?,message=?,scheduled_at=?,status=?,updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND status!='sending'""",
                (task.wxid,task.group_name,task.message,task.scheduled_at,task.status,task.id))
            return cur.rowcount > 0

    def delete(self, task_id: int) -> bool:
        """0.1.3：sending（执行中）任务禁止删除——WHERE 条件保护，返回是否删除成功。"""
        with self.db.transaction() as c:
            cur = c.execute("DELETE FROM tasks WHERE id=? AND status!='sending'", (task_id,))
            return cur.rowcount > 0

    def get(self, task_id: int) -> Optional[dict]:
        with self.db.transaction() as c: row=c.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone()
        return dict(row) if row else None

    def list_all(self) -> list[dict]:
        with self.db.transaction() as c: rows=c.execute("SELECT * FROM tasks ORDER BY scheduled_at,id").fetchall()
        return [dict(r) for r in rows]

    def search_tasks(self, status: Optional[str] = None, group_keyword: str = "",
                     wxid_keyword: str = "", external_keyword: str = "") -> list[dict]:
        """按状态精确匹配 + 群名称/wxid 模糊搜索（0.1.2 界面筛选用，只读）。
        0.1.6：external_keyword 同时模糊匹配外部任务 ID 与标题（TP-016 §9 按外部编号查询）。"""
        sql = "SELECT * FROM tasks WHERE 1=1"
        params: list = []
        if status:
            sql += " AND status=?"
            params.append(status)
        if group_keyword:
            sql += " AND group_name LIKE ? ESCAPE '\\'"
            params.append("%" + _escape_like(group_keyword) + "%")
        if wxid_keyword:
            sql += " AND wxid LIKE ? ESCAPE '\\'"
            params.append("%" + _escape_like(wxid_keyword) + "%")
        if external_keyword:
            sql += " AND (external_task_id LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\')"
            kw = "%" + _escape_like(external_keyword) + "%"
            params.extend([kw, kw])
        sql += " ORDER BY scheduled_at,id"
        with self.db.transaction() as c:
            rows = c.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def find_external(self, external_id: str) -> Optional[dict]:
        with self.db.transaction() as c: row=c.execute("SELECT * FROM tasks WHERE external_task_id=?",(external_id,)).fetchone()
        return dict(row) if row else None

    def due_tasks(self, now_iso: str) -> list[dict]:
        with self.db.transaction() as c:
            rows=c.execute("SELECT * FROM tasks WHERE status='pending' AND scheduled_at<=? ORDER BY scheduled_at,id",(now_iso,)).fetchall()
        return [dict(r) for r in rows]

    def set_status(self, task_id: int, status: str) -> None:
        with self.db.transaction() as c: c.execute("UPDATE tasks SET status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(status,task_id))

    def set_status_if_pending(self, task_id: int, status: str) -> bool:
        """条件更新：仅当任务仍为 pending 时置为目标状态，返回是否更新成功。
        用于调度器防重复执行（第二次调用时任务已非 pending，更新失败即跳过）；
        不新增状态值，不改变既有状态集合定义。"""
        with self.db.transaction() as c:
            cur=c.execute("UPDATE tasks SET status=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND status='pending'",(status,task_id))
            return cur.rowcount > 0

    def add_send_log(self, task_id: int, success: bool, detail: str, simulated: bool = True) -> int:
        """写入发送日志（供调度器使用，避免服务层直连数据库）。

        TP-INT-001：detail 落库前统一 sanitize_text 脱敏（R3 §2 出口补全）——
        失败详情可能回显服务端报文/键值，凭据与个人敏感信息不得进入日志表、
        工作台事件流与导出文件。中文文案（全角冒号）不受键值正则影响。"""
        from .security_utils import sanitize_text
        detail = sanitize_text(detail)
        with self.db.transaction() as c:
            cur=c.execute("INSERT INTO send_logs(task_id,success,detail,simulated) VALUES(?,?,?,?)",
                          (task_id,int(success),detail,int(simulated)))
            return int(cur.lastrowid)

    def list_send_logs(self, task_id: Optional[int] = None) -> list[dict]:
        with self.db.transaction() as c:
            if task_id is None:
                rows=c.execute("SELECT * FROM send_logs ORDER BY id").fetchall()
            else:
                rows=c.execute("SELECT * FROM send_logs WHERE task_id=? ORDER BY id",(task_id,)).fetchall()
        return [dict(r) for r in rows]

    # ---- 0.1.2 调度可靠性：原子认领 / 终态事务 / 超时恢复 ----

    def claim_task(self, task_id: int, now_str: str) -> Optional[str]:
        """原子认领：仅当任务可执行（pending 且到期，或 retry_wait 且重试时间已到）时
        单条 UPDATE 置为 sending 并写认领凭据 claimed_at。
        SQLite 写锁保证多线程/多进程只有一个认领成功；返回凭据，失败返回 None。"""
        claim_token = f"{now_str}#{task_id}"
        with self.db.transaction() as c:
            cur = c.execute("""UPDATE tasks SET status='sending', claimed_at=?, updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND (
                    (status='pending' AND scheduled_at<=?)
                    OR (status='retry_wait' AND next_retry_at IS NOT NULL AND next_retry_at<=?)
                )""", (claim_token, task_id, now_str, now_str))
            return claim_token if cur.rowcount > 0 else None

    def finalize_task(self, task_id: int, claim_token: str, status: str,
                      success: bool, detail: str, simulated: bool = True,
                      attempt: Optional[int] = None, next_retry_at: Optional[str] = None,
                      last_error: Optional[str] = None, retry_increment: bool = False,
                      execution_id: Optional[int] = None, execution_status: Optional[str] = None,
                      lease_id: Optional[int] = None, lease_reason: str = "finished",
                      review_reason: Optional[str] = None,
                      fence_token: Optional[str] = None) -> bool:
        """终态事务：状态更新与发送日志写入在同一事务提交，保证一致性。
        条件 WHERE status='sending' AND claimed_at=凭据：任务被超时恢复接管后，
        旧执行流程的 finalize 失败（返回 False），不会覆盖新状态。

        0.1.5：传入 execution_id 时，同事务联动执行记录终态与租约释放
        （任务状态/发送日志/执行记录/租约四者事务一致）；不传保持旧行为。
        复审 P0-2：传入 fence_token 时主 UPDATE 追加隔离令牌条件（EXISTS 子查询，
        与状态/凭据校验在同一条语句内原子完成）——任务被恢复扫描/节点修改接管后
        令牌已轮换，旧执行者 finalize 直接失败（不覆盖新状态、不误释新租约）。"""
        with self.db.transaction() as c:
            fence_cond, fence_params = "", ()
            if fence_token is not None:
                from .services.send_authorization import FENCE_KEY_PREFIX
                fence_cond = " AND EXISTS(SELECT 1 FROM app_settings WHERE key=? AND value=?)"
                fence_params = (FENCE_KEY_PREFIX + str(task_id), fence_token)
            cur = c.execute("""UPDATE tasks SET status=?, next_retry_at=?, last_error=?,
                    retry_count=retry_count+?, claimed_at=NULL, review_reason=?, updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND status='sending' AND claimed_at=?""" + fence_cond,
                (status, next_retry_at, last_error, 1 if retry_increment else 0,
                 review_reason, task_id, claim_token) + fence_params)
            if cur.rowcount == 0:
                return False
            external_id = None
            if execution_id is not None:
                row = c.execute("SELECT external_task_id FROM tasks WHERE id=?", (task_id,)).fetchone()
                external_id = row["external_task_id"] if row else None
                # 主 UPDATE 成功已原子证明凭据+隔离令牌有效（SQLite 写锁串行化，
                # 接管无法插入本事务中间），执行记录/租约同事务无条件联动。
                c.execute("""UPDATE send_executions SET status=?, detail=?, simulated=?,
                        finished_at=CURRENT_TIMESTAMP WHERE id=?""",
                          (execution_status or status, detail, int(simulated), execution_id))
                if lease_id is not None:
                    c.execute("""UPDATE send_leases SET released_at=CURRENT_TIMESTAMP, release_reason=?
                        WHERE id=? AND released_at IS NULL""", (lease_reason, lease_id))
            c.execute("""INSERT INTO send_logs(task_id,success,detail,simulated,attempt,execution_id,external_task_id)
                VALUES(?,?,?,?,?,?,?)""",
                      (task_id, int(success), detail, int(simulated), attempt, execution_id, external_id))
            return True

    def release_claim_to_pending(self, task_id: int, claim_token: str, reason: str) -> bool:
        """安全回队（复审 P0-3）：已认领但尚未取得发送授权的任务，因节点修改
        等临时性协调原因被拒绝时，条件恢复为 pending（清认领凭据），等待修改
        完成后正常调度。不计失败、不增重试次数；写一条说明日志便于追溯。
        条件 WHERE status='sending' AND claimed_at=凭据：已被接管/已终态的
        任务不会被误回队。返回是否回队成功。"""
        with self.db.transaction() as c:
            cur = c.execute("""UPDATE tasks SET status='pending', claimed_at=NULL,
                    last_error=?, next_retry_at=NULL, updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND status='sending' AND claimed_at=?""",
                (reason, task_id, claim_token))
            if cur.rowcount == 0:
                return False
            row = c.execute("SELECT retry_count, external_task_id FROM tasks WHERE id=?",
                            (task_id,)).fetchone()
            c.execute("""INSERT INTO send_logs(task_id,success,detail,simulated,attempt,external_task_id)
                VALUES(?,0,?,1,?,?)""",
                      (task_id, f"{reason}；任务未发送，已安全回队等待重新调度（不计失败）",
                       (row["retry_count"] or 0) + 1, row["external_task_id"]))
            return True

    def stale_sending(self, cutoff_str: str) -> list[dict]:
        """找出认领超时（claimed_at 早于 cutoff）的 sending 任务——崩溃/异常退出遗留。"""
        with self.db.transaction() as c:
            rows = c.execute("""SELECT * FROM tasks WHERE status='sending'
                AND claimed_at IS NOT NULL AND substr(claimed_at,1,19)<? ORDER BY id""", (cutoff_str,)).fetchall()
        return [dict(r) for r in rows]

    def recover_stale_task(self, task_id: int, claim_token: str, status: str,
                           next_retry_at: Optional[str] = None, last_error: Optional[str] = None,
                           retry_increment: bool = True, log_detail: Optional[str] = None,
                           review_reason: Optional[str] = None) -> bool:
        """恢复接管：仅当任务仍是同一凭据的 sending 时置为目标状态（条件更新原子）。

        0.1.3 原子化：传入 log_detail 时，状态/重试次数/下次重试时间/清凭据与恢复日志
        在同一事务内完成，任一失败整体回滚（attempt=恢复前 retry_count+1）。
        不传 log_detail 保持旧行为（不写日志），兼容既有调用与测试。

        0.1.5：status='needs_review' 时同事务联动——执行记录置 needs_review、
        活跃租约释放（aborted）、review_reason 写入任务；结果不确定的任务
        绝不自动回到发送队列，等待人工核验。"""
        with self.db.transaction() as c:
            cur = c.execute("""UPDATE tasks SET status=?, next_retry_at=?, last_error=?,
                    retry_count=retry_count+?, claimed_at=NULL, review_reason=?, updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND status='sending' AND claimed_at=?""",
                (status, next_retry_at, last_error, 1 if retry_increment else 0,
                 review_reason, task_id, claim_token))
            if cur.rowcount == 0:
                return False
            execution_id = None
            external_id = None
            if status == "needs_review":
                row = c.execute("SELECT external_task_id FROM tasks WHERE id=?", (task_id,)).fetchone()
                external_id = row["external_task_id"] if row else None
                ex = c.execute("""SELECT id FROM send_executions
                    WHERE task_id=? AND status IN ('authorized','sending')""", (task_id,)).fetchone()
                if ex is not None:
                    execution_id = ex["id"]
                    c.execute("""UPDATE send_executions SET status='needs_review', detail=?,
                        finished_at=CURRENT_TIMESTAMP WHERE id=?""",
                              (review_reason or last_error or "执行超时，结果不确定", execution_id))
                c.execute("""UPDATE send_leases SET released_at=CURRENT_TIMESTAMP,
                    release_reason='aborted_stale_recovery' WHERE task_id=? AND released_at IS NULL""",
                          (task_id,))
                # fencing（复审 P0-2）：接管即轮换隔离令牌，旧执行者凭旧令牌
                # 无法续租/覆盖新状态（finalize_task 同事务校验令牌）
                from .services.send_authorization import SendAuthorizationService
                SendAuthorizationService(self.db).rotate_fence(c, task_id)
            if log_detail is not None:
                row = c.execute("SELECT retry_count FROM tasks WHERE id=?", (task_id,)).fetchone()
                post_count = row["retry_count"] or 0
                attempt = post_count if retry_increment else post_count + 1
                c.execute("""INSERT INTO send_logs(task_id,success,detail,simulated,attempt,execution_id,external_task_id)
                    VALUES(?,?,?,?,?,?,?)""",
                          (task_id, 0, log_detail, 1, attempt, execution_id, external_id))
            return True

    def retry_ready_tasks(self, now_str: str) -> list[dict]:
        """重试时间已到的 retry_wait 任务。"""
        with self.db.transaction() as c:
            rows = c.execute("""SELECT * FROM tasks WHERE status='retry_wait'
                AND next_retry_at IS NOT NULL AND next_retry_at<=? ORDER BY next_retry_at,id""", (now_str,)).fetchall()
        return [dict(r) for r in rows]

    # ---- 0.1.5 发送执行记录 / 租约 / 核验日志（数据层查询） ----

    def list_executions(self, task_id: int) -> list[dict]:
        """任务的全部执行记录（按执行序号），供日志追溯与核验界面。"""
        with self.db.transaction() as c:
            rows = c.execute("SELECT * FROM send_executions WHERE task_id=? ORDER BY attempt,id",
                             (task_id,)).fetchall()
        return [dict(r) for r in rows]

    def latest_execution(self, task_id: int) -> Optional[dict]:
        with self.db.transaction() as c:
            row = c.execute("""SELECT * FROM send_executions WHERE task_id=?
                ORDER BY attempt DESC, id DESC LIMIT 1""", (task_id,)).fetchone()
        return dict(row) if row else None

    def latest_execution_time(self, task_id: int) -> Optional[str]:
        """任务最近一次实际执行开始时间（无执行记录返回 None）。"""
        ex = self.latest_execution(task_id)
        return ex["started_at"] if ex else None

    def count_by_status(self, status: str) -> int:
        """统计指定状态的任务数量（TP-ENG-001-R1：运行状态查询用）。"""
        with self.db.transaction() as c:
            row = c.execute("SELECT COUNT(*) AS n FROM tasks WHERE status=?", (status,)).fetchone()
            return int(row["n"])

    def cancel_task(self, task_id: int) -> bool:
        """取消 pending/retry_wait/paused 状态的任务（TP-ENG-001-R1）。

        仅允许取消未进入执行流程的任务；sending/needs_review/终态拒绝。
        返回是否取消成功。"""
        with self.db.transaction() as c:
            cur = c.execute(
                """UPDATE tasks SET status='cancelled', last_error='用户取消任务',
                       next_retry_at=NULL, claimed_at=NULL, updated_at=CURRENT_TIMESTAMP
                   WHERE id=? AND status IN ('pending','retry_wait','paused')""",
                (task_id,))
            return cur.rowcount > 0

    def active_lease_count(self) -> int:
        """当前活跃租约数（released_at IS NULL）。节点修改前必须等待清零或转核验。"""
        with self.db.transaction() as c:
            row = c.execute("SELECT COUNT(*) AS n FROM send_leases WHERE released_at IS NULL").fetchone()
        return int(row["n"])

    def active_lease_heartbeat(self, task_id: int) -> Optional[str]:
        """任务活跃租约的最近心跳时间（无活跃租约返回 None）。复审 P0-2。"""
        with self.db.transaction() as c:
            row = c.execute("""SELECT heartbeat_at FROM send_leases
                WHERE task_id=? AND released_at IS NULL""", (task_id,)).fetchone()
        return row["heartbeat_at"] if row else None

    def list_review_logs(self, task_id: Optional[int] = None) -> list[dict]:
        with self.db.transaction() as c:
            if task_id is None:
                rows = c.execute("SELECT * FROM review_logs ORDER BY id").fetchall()
            else:
                rows = c.execute("SELECT * FROM review_logs WHERE task_id=? ORDER BY id", (task_id,)).fetchall()
        return [dict(r) for r in rows]

    def get_setting(self, key: str) -> Optional[str]:
        with self.db.transaction() as c:
            row=c.execute("SELECT value FROM app_settings WHERE key=?",(key,)).fetchone()
        return row["value"] if row else None

    def set_setting(self, key: str, value: str) -> None:
        with self.db.transaction() as c:
            c.execute("""INSERT INTO app_settings(key,value) VALUES(?,?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=CURRENT_TIMESTAMP""",(key,value))

    # ---- 0.1.6 TP-016：外部任务标准快照 / 外部状态变化日志 ----

    def upsert_external_meta(self, meta: dict) -> None:
        """保存外部任务十字段标准快照（按 external_task_id 幂等更新）。
        raw_json 只允许存脱敏后的原始报文摘要，不得包含 API Key 等凭据。"""
        with self.db.transaction() as c:
            c.execute("""INSERT INTO task_external_meta(task_id,external_task_id,title,wxid,group_name,
                    message,scheduled_at,status,source,external_created_at,external_updated_at,
                    raw_json,redact_note,synced_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(external_task_id) DO UPDATE SET
                    task_id=excluded.task_id, title=excluded.title, wxid=excluded.wxid,
                    group_name=excluded.group_name, message=excluded.message,
                    scheduled_at=excluded.scheduled_at, status=excluded.status, source=excluded.source,
                    external_created_at=excluded.external_created_at, external_updated_at=excluded.external_updated_at,
                    raw_json=excluded.raw_json, redact_note=excluded.redact_note,
                    synced_at=excluded.synced_at, updated_at=CURRENT_TIMESTAMP""",
                (meta["task_id"], meta["external_task_id"], meta.get("title", ""), meta.get("wxid", ""),
                 meta.get("group_name", ""), meta.get("message", ""), meta.get("scheduled_at", ""),
                 meta.get("status", "pending"), meta.get("source", "api"),
                 meta.get("external_created_at"), meta.get("external_updated_at"),
                 meta.get("raw_json", ""), meta.get("redact_note", ""), meta.get("synced_at")))

    def get_external_meta(self, external_id: str) -> Optional[dict]:
        with self.db.transaction() as c:
            row = c.execute("SELECT * FROM task_external_meta WHERE external_task_id=?", (external_id,)).fetchone()
        return dict(row) if row else None

    def list_external_meta(self) -> list[dict]:
        with self.db.transaction() as c:
            rows = c.execute("SELECT * FROM task_external_meta ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def add_sync_status_log(self, task_id: int, external_status: str, from_status: Optional[str],
                            to_status: Optional[str], reason: str = "", source: str = "api",
                            external_task_id: Optional[str] = None) -> int:
        """外部状态变化日志（来源/时间/前后状态/原因，追加式）。"""
        with self.db.transaction() as c:
            cur = c.execute("""INSERT INTO sync_status_logs(task_id,external_task_id,source,external_status,
                    from_status,to_status,reason) VALUES(?,?,?,?,?,?,?)""",
                (task_id, external_task_id, source, external_status, from_status, to_status, reason))
            return int(cur.lastrowid)

    def list_sync_status_logs(self, task_id: Optional[int] = None) -> list[dict]:
        with self.db.transaction() as c:
            if task_id is None:
                rows = c.execute("SELECT * FROM sync_status_logs ORDER BY id").fetchall()
            else:
                rows = c.execute("SELECT * FROM sync_status_logs WHERE task_id=? ORDER BY id", (task_id,)).fetchall()
        return [dict(r) for r in rows]

    def apply_external_status(self, task_id: int, new_status: str, external_status: str,
                              reason: str = "", source: str = "api",
                              external_task_id: Optional[str] = None,
                              allowed_from: tuple = ("pending", "retry_wait", "paused", "stopped")) -> bool:
        """外部状态映射的条件落库（单事务）：仅当任务当前状态在 allowed_from 内
        才更新本地状态与 external_status，并同事务写状态变化日志。
        sending/needs_review/终态任务不在默认允许集内——不打断在途发送保护。
        返回是否实际变更。"""
        with self.db.transaction() as c:
            row = c.execute("SELECT status, external_status FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row is None:
                return False
            from_status = row["status"]
            if from_status not in allowed_from:
                # 不允许变更（如 sending）：仍记录一条日志说明原因，不改任务状态
                c.execute("""INSERT INTO sync_status_logs(task_id,external_task_id,source,external_status,
                        from_status,to_status,reason) VALUES(?,?,?,?,?,?,?)""",
                    (task_id, external_task_id, source, external_status, from_status, from_status, reason))
                return False
            cur = c.execute("""UPDATE tasks SET status=?, external_status=?, sync_error=NULL,
                    updated_at=CURRENT_TIMESTAMP WHERE id=? AND status=?""",
                (new_status, external_status, task_id, from_status))
            if cur.rowcount == 0:
                return False
            c.execute("""INSERT INTO sync_status_logs(task_id,external_task_id,source,external_status,
                    from_status,to_status,reason) VALUES(?,?,?,?,?,?,?)""",
                (task_id, external_task_id, source, external_status, from_status, new_status, reason))
            return True

    def apply_external_content_update(self, task_id: int, fields: dict, external_updated_at: str,
                                      reason: str = "外部任务内容变更", source: str = "api",
                                      external_task_id: Optional[str] = None,
                                      allowed_from: tuple = ("pending", "retry_wait", "paused", "stopped")) -> bool:
        """外部任务内容变更的条件落库（TP-API-001，单事务）。

        仅当任务当前状态在 allowed_from 内才更新内容字段（title/group_name/
        message/scheduled_at）与 external_updated_at/synced_at，并同事务写
        同步日志。sending/needs_review/终态不在允许集内——不打断在途发送保护。
        fields 只允许内容四字段；wxid 不在此更新（节点归属变更须走状态保护路径）。
        返回是否实际变更。"""
        allowed_fields = {"title", "group_name", "message", "scheduled_at"}
        sets, params = [], []
        for key, value in fields.items():
            if key not in allowed_fields:
                raise ValueError(f"不允许更新字段：{key}")
            sets.append(f"{key}=?")
            params.append(value)
        if not sets:
            return False
        sets += ["external_updated_at=?", "synced_at=?", "updated_at=CURRENT_TIMESTAMP"]
        from .time_utils import business_now_str
        now = business_now_str()  # R3 §3：固定业务时区（naive 形态、上海语义）
        params += [external_updated_at, now, task_id]
        with self.db.transaction() as c:
            row = c.execute("SELECT status, external_status FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row is None:
                return False
            from_status = row["status"]
            if from_status not in allowed_from:
                c.execute("""INSERT INTO sync_status_logs(task_id,external_task_id,source,external_status,
                        from_status,to_status,reason) VALUES(?,?,?,?,?,?,?)""",
                    (task_id, external_task_id, source, row["external_status"],
                     from_status, from_status, reason + "（在途发送/终态保护，未更新）"))
                return False
            placeholders = ",".join(sets[:-1])  # updated_at=CURRENT_TIMESTAMP 无占位符
            cur = c.execute(f"UPDATE tasks SET {placeholders} WHERE id=? AND status=?",
                            params + [from_status])
            if cur.rowcount == 0:
                return False
            c.execute("""INSERT INTO sync_status_logs(task_id,external_task_id,source,external_status,
                    from_status,to_status,reason) VALUES(?,?,?,?,?,?,?)""",
                (task_id, external_task_id, source, row["external_status"],
                 from_status, from_status, reason))
            return True

    # ---- TP-UI-001：工作台首页真实统计 / 发送记录查询（只读，不改表结构） ----

    def dashboard_stats(self, today: str) -> dict:
        """首页数据卡片统计（全部来自 SQLite 真实数据，禁止固定假数据）。

        口径：today_total=计划时间(scheduled_at)在今日的任务数；
        success_total=累计已成功（simulated/completed 终态）；
        waiting_total=累计等待执行（pending/retry_wait）；
        failed_total=累计失败（failed）；review_total=累计待人工核验（needs_review）。
        today 格式 YYYY-MM-DD（本地日期，与 scheduled_at 前 10 位比较）。"""
        with self.db.transaction() as c:
            row = c.execute("""SELECT
                SUM(CASE WHEN substr(scheduled_at,1,10)=? THEN 1 ELSE 0 END) AS today_total,
                SUM(CASE WHEN status IN ('simulated','completed') THEN 1 ELSE 0 END) AS success_total,
                SUM(CASE WHEN status IN ('pending','retry_wait') THEN 1 ELSE 0 END) AS waiting_total,
                SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed_total,
                SUM(CASE WHEN status='needs_review' THEN 1 ELSE 0 END) AS review_total,
                COUNT(*) AS all_total
                FROM tasks""", (today,)).fetchone()
        return {k: int(row[k] or 0) for k in
                ("today_total", "success_total", "waiting_total", "failed_total", "review_total", "all_total")}

    def recent_tasks(self, limit: int = 10) -> list[dict]:
        """最近任务列表（按最近更新排序），附最近一次发送日志结果（子查询）。"""
        with self.db.transaction() as c:
            rows = c.execute("""SELECT t.*,
                (SELECT l.detail FROM send_logs l WHERE l.task_id=t.id ORDER BY l.id DESC LIMIT 1) AS last_result,
                (SELECT l.success FROM send_logs l WHERE l.task_id=t.id ORDER BY l.id DESC LIMIT 1) AS last_success
                FROM tasks t ORDER BY t.updated_at DESC, t.id DESC LIMIT ?""", (int(limit),)).fetchall()
        return [dict(r) for r in rows]

    def search_send_logs(self, keyword: str = "", success=None, limit: int = 500) -> list[dict]:
        """发送记录页查询（TP-UI-001 §5.5）：日志 JOIN 任务，附群名/消息摘要/外部编号。
        keyword 模糊匹配任务ID/外部任务编号/群名称/详情（TP-UI-002-05 扩展外部编号）；
        success=None 全部 / True 成功 / False 失败。"""
        sql = """SELECT l.*, t.group_name AS task_group, t.message AS task_message,
                t.external_task_id AS task_external_id
                FROM send_logs l LEFT JOIN tasks t ON t.id=l.task_id WHERE 1=1"""
        params: list = []
        if success is not None:
            sql += " AND l.success=?"
            params.append(int(bool(success)))
        if keyword:
            # TP-UI-002-05：外部编号双来源匹配——日志自带编号（核验等写入）或任务表编号（add_send_log 不写日志列）
            sql += (" AND (CAST(l.task_id AS TEXT) LIKE ? ESCAPE '\\' OR l.external_task_id LIKE ? ESCAPE '\\'"
                    " OR t.external_task_id LIKE ? ESCAPE '\\'"
                    " OR t.group_name LIKE ? ESCAPE '\\' OR l.detail LIKE ? ESCAPE '\\')")
            kw = "%" + _escape_like(keyword) + "%"
            params.extend([kw, kw, kw, kw, kw])
        sql += " ORDER BY l.id DESC LIMIT ?"
        params.append(int(limit))
        with self.db.transaction() as c:
            rows = c.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    # ---- TP-UI-003：工作台只读查询（不改表结构、零迁移） ----

    def workbench_stats(self, today: str) -> dict:
        """工作台四卡＋扩展统计（全部 SQLite 真实查询，禁止示例数字）。

        口径：today_total=计划时间(scheduled_at)前10位等于今日的任务数；
        today_success/today_failed/today_waiting=今日任务中分别处于
        成功（simulated/completed）、失败（failed）、待执行（pending/retry_wait）的数量；
        running_total/review_total=全库执行中（sending）/待人工核验（needs_review）；
        all_total=全库任务数。空库全部为 0。"""
        with self.db.transaction() as c:
            row = c.execute("""SELECT
                SUM(CASE WHEN substr(scheduled_at,1,10)=? THEN 1 ELSE 0 END) AS today_total,
                SUM(CASE WHEN substr(scheduled_at,1,10)=? AND status IN ('simulated','completed')
                    THEN 1 ELSE 0 END) AS today_success,
                SUM(CASE WHEN substr(scheduled_at,1,10)=? AND status='failed'
                    THEN 1 ELSE 0 END) AS today_failed,
                SUM(CASE WHEN substr(scheduled_at,1,10)=? AND status IN ('pending','retry_wait')
                    THEN 1 ELSE 0 END) AS today_waiting,
                SUM(CASE WHEN status='sending' THEN 1 ELSE 0 END) AS running_total,
                SUM(CASE WHEN status='needs_review' THEN 1 ELSE 0 END) AS review_total,
                COUNT(*) AS all_total
                FROM tasks""", (today, today, today, today)).fetchone()
        return {k: int(row[k] or 0) for k in
                ("today_total", "today_success", "today_failed", "today_waiting",
                 "running_total", "review_total", "all_total")}

    def workbench_tasks(self, keyword: str = "", status: Optional[str] = None,
                        platform: Optional[str] = None, limit: int = 500) -> list[dict]:
        """工作台任务列表：关键词（标题/外部编号/群名）＋状态精确＋平台来源筛选。

        platform：hnwb/sxjob/manual/None（全部）。平台按去重键前缀归类
        （platform_of_external_id），SQL 只做前缀过滤，逐行再精确归类。
        附最近一次发送日志结果（last_result/last_success，子查询）。"""
        sql = """SELECT t.*,
            (SELECT l.detail FROM send_logs l WHERE l.task_id=t.id ORDER BY l.id DESC LIMIT 1) AS last_result,
            (SELECT l.success FROM send_logs l WHERE l.task_id=t.id ORDER BY l.id DESC LIMIT 1) AS last_success
            FROM tasks t WHERE 1=1"""
        params: list = []
        if status:
            sql += " AND t.status=?"
            params.append(status)
        if keyword:
            sql += (" AND (t.title LIKE ? ESCAPE '\\' OR t.external_task_id LIKE ? ESCAPE '\\'"
                    " OR t.group_name LIKE ? ESCAPE '\\')")
            kw = "%" + _escape_like(keyword) + "%"
            params.extend([kw, kw, kw])
        if platform == "manual":
            sql += " AND (t.external_task_id IS NULL OR t.external_task_id='')"
        elif platform == "hnwb":
            # 无前缀（含 NULL/空以外）＝hnwb/旧记录口径；手工任务由 manual 分支承接
            sql += (" AND t.external_task_id IS NOT NULL AND t.external_task_id!=''"
                    " AND t.external_task_id NOT LIKE '%:%'")
        elif platform:
            sql += " AND t.external_task_id LIKE ? ESCAPE '\\'"
            params.append(_escape_like(platform) + ":%")
        sql += " ORDER BY t.updated_at DESC, t.id DESC LIMIT ?"
        params.append(int(limit))
        with self.db.transaction() as c:
            rows = c.execute(sql, params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["platform"] = platform_of_external_id(d.get("external_task_id"))
            if platform and d["platform"] != platform:
                continue  # 未知前缀等边界：精确归类后剔除，不猜值
            out.append(d)
        return out

    def task_execution_summary(self, task_id: int) -> Optional[dict]:
        """单任务执行统计（仅真实执行记录，不虚构进度）。

        total_attempts=执行记录总数；success/failed/needs_review/inflight 按
        send_executions.status 统计；last_started_at/last_finished_at 取最近执行。
        任务不存在返回 None。"""
        with self.db.transaction() as c:
            t = c.execute("SELECT id FROM tasks WHERE id=?", (task_id,)).fetchone()
            if t is None:
                return None
            rows = c.execute("""SELECT status, COUNT(*) AS n FROM send_executions
                WHERE task_id=? GROUP BY status""", (task_id,)).fetchall()
            last = c.execute("""SELECT started_at, finished_at FROM send_executions
                WHERE task_id=? ORDER BY attempt DESC, id DESC LIMIT 1""", (task_id,)).fetchone()
        counts = {r["status"]: int(r["n"]) for r in rows}
        total = sum(counts.values())
        success = counts.get("simulated", 0) + counts.get("completed", 0) + counts.get("success", 0)
        failed = counts.get("failed", 0)
        review = counts.get("needs_review", 0)
        inflight = counts.get("authorized", 0) + counts.get("sending", 0)
        return {"task_id": int(task_id), "total_attempts": total,
                "success": success, "failed": failed, "needs_review": review,
                "inflight": inflight,
                "last_started_at": last["started_at"] if last else None,
                "last_finished_at": last["finished_at"] if last else None}

    def task_content_ledger(self, task_id: int) -> list[dict]:
        """内容账簿：每条执行记录一行（序号/状态/时间/详情/模拟标记）。

        数据模型现状：一个任务一条消息内容，多次执行产生多条记录；
        账簿按执行记录呈现（不虚构多条内容）。附任务消息摘要供界面展示。
        任务不存在返回 []。"""
        with self.db.transaction() as c:
            t = c.execute("SELECT message, title FROM tasks WHERE id=?", (task_id,)).fetchone()
            if t is None:
                return []
            rows = c.execute("""SELECT id, attempt, status, simulated, detail,
                    started_at, finished_at FROM send_executions
                WHERE task_id=? ORDER BY attempt, id""", (task_id,)).fetchall()
        message = t["message"] or ""
        summary = message.strip().splitlines()[0][:80] if message.strip() else (t["title"] or "（无内容）")
        return [{"seq": i + 1, "execution_id": r["id"], "attempt": r["attempt"],
                 "status": r["status"], "simulated": bool(r["simulated"]),
                 "detail": r["detail"], "started_at": r["started_at"],
                 "finished_at": r["finished_at"], "summary": summary,
                 "full_message": message}
                for i, r in enumerate(rows)]

    def runtime_events(self, limit: int = 300, level: Optional[str] = None,
                       source: Optional[str] = None) -> list[dict]:
        """运行事件流（只读聚合既有日志表，按时间倒序）。

        来源：send（send_logs）/status（sync_status_logs）/review（review_logs）。
        level：info/warning/error（send 失败=error、核验=warning、状态变化=info，
        状态变化 reason 含"失败/错误/异常"升级为 warning）。
        时间统一 ISO：SQLite CURRENT_TIMESTAMP（UTC 空格分隔）转本地 ISO。
        不读取任何含密钥的配置原文。"""
        from datetime import datetime, timezone
        def _iso(text):
            if not text:
                return ""
            try:
                if "T" in text:
                    return text
                dt = datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                return dt.astimezone().strftime("%Y-%m-%dT%H:%M:%S")
            except ValueError:
                return text
        events: list[dict] = []
        with self.db.transaction() as c:
            if source in (None, "send"):
                for r in c.execute("""SELECT l.id, l.task_id, l.success, l.detail, l.simulated,
                        l.created_at, t.external_task_id FROM send_logs l
                        LEFT JOIN tasks t ON t.id=l.task_id ORDER BY l.id DESC LIMIT ?""",
                        (int(limit),)).fetchall():
                    ok = bool(r["success"])
                    events.append({"time": _iso(r["created_at"]),
                                   "level": "info" if ok else "error",
                                   "source": "send", "task_id": r["task_id"],
                                   "external_task_id": r["external_task_id"],
                                   "simulated": bool(r["simulated"]),
                                   "text": ("模拟发送成功：" if r["simulated"] and ok else
                                            ("发送成功：" if ok else "发送失败：")) + (r["detail"] or "")})
            if source in (None, "status"):
                for r in c.execute("""SELECT id, task_id, external_task_id, source, external_status,
                        from_status, to_status, reason, created_at FROM sync_status_logs
                        ORDER BY id DESC LIMIT ?""", (int(limit),)).fetchall():
                    reason = r["reason"] or ""
                    lvl = "warning" if any(k in reason for k in ("失败", "错误", "异常")) else "info"
                    events.append({"time": _iso(r["created_at"]), "level": lvl,
                                   "source": "status", "task_id": r["task_id"],
                                   "external_task_id": r["external_task_id"], "simulated": None,
                                   "text": f"状态变化：{r['from_status'] or '—'} → {r['to_status'] or '—'}"
                                           + (f"（{reason}）" if reason else "")})
            if source in (None, "review"):
                for r in c.execute("""SELECT id, task_id, action, reason, result, operator, created_at
                        FROM review_logs ORDER BY id DESC LIMIT ?""", (int(limit),)).fetchall():
                    events.append({"time": _iso(r["created_at"]), "level": "warning",
                                   "source": "review", "task_id": r["task_id"],
                                   "external_task_id": None, "simulated": None,
                                   "text": f"人工核验：{r['action']}（{r['result']}）{r['reason'] or ''}"})
        if level:
            events = [e for e in events if e["level"] == level]
        events.sort(key=lambda e: e["time"], reverse=True)
        return events[:int(limit)]