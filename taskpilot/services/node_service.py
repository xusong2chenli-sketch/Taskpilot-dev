"""单机单节点 wxid 配置服务（0.1.4 新增）。

产品规则（产品负责人正式确认的第一版规则）：
- 一台电脑只允许配置一个节点 wxid，是本机唯一有效的任务接收标识；
- 任务 wxid 必须与节点 wxid 字符串精确一致才可导入/执行；
- 空/NULL/纯空格 wxid 一律拒绝（0.1.3 的空 wxid 兼容放行已废除）；
- 未配置/待确认状态下禁止任务执行；
- 历史多账号（>1 条）升级后进入待确认状态，不擅自选择、不删除记录，
  用户明确选定唯一节点后才恢复执行。

存储：app_settings 单键 node_config（JSON），一次条件 UPSERT 原子写入；
变更日志 node_change_log 追加式 JSON 数组（时间/操作/前后 wxid/结果，无凭据）。
wx_accounts 表保留为节点信息载体（名称/备注）与历史档案，不删除任何行。

并发安全：configure/confirm_pending 用单条条件 UPDATE（WHERE state=期望前态），
SQLite 写锁串行化，多线程/多进程并发配置只有一个成功。
"""
import json
import logging
from datetime import datetime
from typing import Optional

from ..database import Database
from ..migrations import NODE_CONFIG_KEY, NODE_CHANGE_LOG_KEY, NODE_CHANGE_LOCK_KEY
from .account_service import AccountRepository, AccountService

logger = logging.getLogger(__name__)

STATE_UNCONFIGURED = "unconfigured"
STATE_CONFIGURED = "configured"
STATE_PENDING = "pending_confirm"

def _now_str() -> str:
    # R3 §3：业务时间戳固定 Asia/Shanghai，不依赖系统时区
    from ..time_utils import business_now_str
    return business_now_str()

def _change_lock_exists(conn) -> bool:
    """节点修改锁是否存在（存在即修改进行中，发送授权/其他修改一律拒绝）。"""
    return conn.execute("SELECT 1 FROM app_settings WHERE key=?",
                        (NODE_CHANGE_LOCK_KEY,)).fetchone() is not None

def normalize_wxid(wxid) -> str:
    """节点/任务 wxid 规范化：仅去除首尾空格；None→空串。不做大小写等任何转换。"""
    return (wxid or "").strip()

class NodeService:
    """唯一节点配置与校验。所有公开写入口在此管控，AccountService 降级为档案数据层。"""

    def __init__(self, db: Database, accounts: Optional[AccountService] = None):
        self.db = db
        self.accounts = accounts or AccountService(AccountRepository(db))

    # ---- 读取 ----

    def get_node(self) -> dict:
        """当前节点配置 {wxid, state, configured_at, version}；键缺失时视为未配置（防御）。

        0.1.5：version 为节点版本标识（发送授权快照与租约携带），每次节点
        配置/变更/确认递增；旧数据无 version 字段视为 1（v4 迁移已补值）。"""
        with self.db.transaction() as c:
            row = c.execute("SELECT value FROM app_settings WHERE key=?", (NODE_CONFIG_KEY,)).fetchone()
        if row is None:
            return {"wxid": "", "state": STATE_UNCONFIGURED, "configured_at": None, "version": 0}
        try:
            data = json.loads(row["value"])
        except (ValueError, TypeError):
            logger.error("node_config 值损坏，按未配置处理")
            return {"wxid": "", "state": STATE_UNCONFIGURED, "configured_at": None, "version": 0}
        try:
            version = int(data.get("version") or 1)
        except (ValueError, TypeError):
            version = 1
        return {"wxid": data.get("wxid") or "", "state": data.get("state") or STATE_UNCONFIGURED,
                "configured_at": data.get("configured_at"), "version": version}

    def is_active(self) -> bool:
        """节点处于有效可执行状态：已配置且 wxid 非空。"""
        node = self.get_node()
        return node["state"] == STATE_CONFIGURED and bool(node["wxid"])

    def change_log(self) -> list[dict]:
        with self.db.transaction() as c:
            row = c.execute("SELECT value FROM app_settings WHERE key=?", (NODE_CHANGE_LOG_KEY,)).fetchone()
        if row is None:
            return []
        try:
            return json.loads(row["value"])
        except (ValueError, TypeError):
            return []

    # ---- 校验（同步/任务服务/调度/发送守卫共用） ----

    def validate_task_wxid(self, wxid) -> tuple[bool, str]:
        """任务 wxid 是否允许在本机导入/执行。精确匹配，空值拒绝，未配置拒绝。"""
        node = self.get_node()
        if node["state"] == STATE_PENDING:
            return False, "本机存在多个历史账号，节点待确认；请先在节点配置中选定唯一节点 wxid"
        if node["state"] != STATE_CONFIGURED or not node["wxid"]:
            return False, "本机未配置节点 wxid；请先完成节点配置（配置前禁止导入与执行任务）"
        task_wxid = normalize_wxid(wxid)
        if not task_wxid:
            return False, "任务 wxid 为空（含 NULL/纯空格），拒绝接收与执行（单机单节点规则）"
        if task_wxid != node["wxid"]:
            return False, f"任务 wxid 与本机节点不一致：任务={task_wxid}，节点={node['wxid']}（精确匹配，拒绝）"
        return True, ""

    # ---- 配置写入（原子） ----

    def configure(self, wxid: str, display_name: str = "", note: str = "") -> dict:
        """首次配置唯一节点（仅未配置状态允许）。已配置须走 change_node（二次确认语义）。

        并发安全：条件 UPDATE WHERE state=unconfigured，多线程只有一个成功。
        """
        wxid = normalize_wxid(wxid)
        if not wxid:
            raise ValueError("节点 wxid 不能为空（去除首尾空格后仍为空则拒绝）")
        node = self.get_node()
        if node["state"] == STATE_PENDING:
            raise ValueError("存在多个历史账号待确认，请先选定唯一节点，不能直接新增配置")
        if node["state"] == STATE_CONFIGURED:
            raise ValueError(f"本机已配置节点 {node['wxid']}；一台电脑只允许一个节点，如需更换请使用修改节点功能")
        config = {"wxid": wxid, "state": STATE_CONFIGURED, "configured_at": _now_str(),
                  "version": node["version"] + 1}
        with self.db.transaction() as c:
            if _change_lock_exists(c):
                raise ValueError("节点修改正在进行中，本次配置被拒绝（并发协调保护），请稍后重试")
            cur = c.execute("""UPDATE app_settings SET value=?,updated_at=CURRENT_TIMESTAMP
                WHERE key=? AND json_extract(value,'$.state')='unconfigured'""",
                            (json.dumps(config, ensure_ascii=False), NODE_CONFIG_KEY))
            if cur.rowcount == 0:
                raise ValueError("节点配置已存在或状态已变化（并发配置被拒绝）；一台电脑只允许一个节点")
            # 节点信息载体：wx_accounts 保留名称/备注（已有同 wxid 档案则更新信息）
            existing = c.execute("SELECT id FROM wx_accounts WHERE wxid=?", (wxid,)).fetchone()
            if existing:
                c.execute("""UPDATE wx_accounts SET display_name=?,note=?,enabled=1,
                    updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                          (display_name.strip(), note.strip(), existing["id"]))
            else:
                c.execute("""INSERT INTO wx_accounts(wxid,display_name,enabled,note,instance_tag)
                    VALUES(?,?,1,?, '')""", (wxid, display_name.strip(), note.strip()))
            self._append_log_conn(c, "首次配置节点", None, wxid, STATE_CONFIGURED, "用户配置唯一节点 wxid")
        logger.info("节点配置成功：%s", wxid)
        return self.get_node()

    def _append_log_conn(self, conn, operation: str, from_wxid, to_wxid, result: str, detail: str) -> None:
        row = conn.execute("SELECT value FROM app_settings WHERE key=?", (NODE_CHANGE_LOG_KEY,)).fetchone()
        try:
            entries = json.loads(row["value"]) if row else []
        except (ValueError, TypeError):
            entries = []
        entries.append({"time": _now_str(), "operation": operation, "from_wxid": from_wxid,
                        "to_wxid": to_wxid or None, "result": result, "detail": detail})
        conn.execute("""INSERT INTO app_settings(key,value) VALUES(?,?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=CURRENT_TIMESTAMP""",
                     (NODE_CHANGE_LOG_KEY, json.dumps(entries, ensure_ascii=False)))

    def change_node(self, new_wxid: str, display_name: str = "", note: str = "",
                    lease_wait_seconds: Optional[float] = None) -> dict:
        """修改节点 wxid（UI 层负责二次确认）。0.1.5 并发协调流程：

        ① 事务A 条件插入 node_change_lock（已存在→拒绝，修改互斥）；
           加锁后发送授权拒绝启动新发送（修改期间禁止新发送）。
        ② 等待活跃发送租约清零（在途任务安全完成，finalize 同事务释放租约）；
           等待超时后只把执行者已失联（心跳陈旧）的在途任务转 needs_review。
           TP-015-FIX01 P0-2：若仍有心跳新鲜的存活执行者，延长等待其安全完成；
           延长等待后仍未完成 → 安全取消本次修改（抛错，except 兜底删锁，
           配置不变）——超时不等于发送已停止，绝不强制接管存活执行者。
        ③ 事务B 单事务写新配置（version+1）+档案停用/启用+清扫不匹配
           pending/retry_wait → failed（原语义保留）+删除修改锁。
        绝不触碰已终态任务；不删除任何历史任务与发送日志。
        """
        new_wxid = normalize_wxid(new_wxid)
        if not new_wxid:
            raise ValueError("节点 wxid 不能为空")
        node = self.get_node()
        if node["state"] == STATE_PENDING:
            raise ValueError("存在多个历史账号待确认，请先选定唯一节点")
        if node["state"] != STATE_CONFIGURED:
            raise ValueError("本机尚未配置节点，请先完成首次配置")
        old_wxid = node["wxid"]
        # ① 修改互斥锁（条件 INSERT：并发修改只有一个成功）
        lock = {"started_at": _now_str(), "from_wxid": old_wxid, "to_wxid": new_wxid}
        with self.db.transaction() as c:
            cur = c.execute("""INSERT INTO app_settings(key,value) VALUES(?,?)
                ON CONFLICT(key) DO NOTHING""",
                            (NODE_CHANGE_LOCK_KEY, json.dumps(lock, ensure_ascii=False)))
            if cur.rowcount == 0:
                raise ValueError("另一节点修改正在进行中（并发修改被拒绝），请稍后重试")
        try:
            # ② 等待在途发送安全完成；超时未完成的转人工核验
            from .send_authorization import SendAuthorizationService
            auth = SendAuthorizationService(self.db)
            wait = auth.lease_wait_seconds if lease_wait_seconds is None else lease_wait_seconds
            waited = auth.wait_leases_drained(wait)
            if not waited:
                # 复审 P0-2：先只接管执行者心跳失联的在途发送；心跳仍新鲜
                # （执行者存活、长耗时发送）给延长等待窗口，不冒险打断。
                from datetime import datetime as _dt
                from ..repository import TaskRepository
                from .settings_service import SettingsService
                repo = TaskRepository(self.db)
                timeout = SettingsService(repo).get_claim_timeout()
                converted = auth.abort_inflight_to_review(
                    f"节点修改等待在途发送超时（{old_wxid} → {new_wxid}），执行者失联，发送结果不确定，转人工核验",
                    now_dt=_dt.now(), timeout_seconds=timeout)
                if repo.active_lease_count() > 0:
                    # 仍有在途（执行者存活或期间新租约）：延长等待其安全完成
                    waited = auth.wait_leases_drained(max(wait, auth.heartbeat_interval * 2))
                    if not waited:
                        # TP-015-FIX01 P0-2：超时不等于发送已停止。先接管期间
                        # 新失联者；若仍有心跳新鲜的存活执行者，安全取消
                        # 本次修改（except 兜底删锁，配置不变）——绝不强制接管
                        # 存活执行者、绝不释放其执行保护（宁可修改失败不冒险）。
                        converted += auth.abort_inflight_to_review(
                            f"节点修改等待在途发送超时（{old_wxid} → {new_wxid}），执行者失联，发送结果不确定，转人工核验",
                            now_dt=_dt.now(), timeout_seconds=timeout)
                        if repo.active_lease_count() > 0:
                            raise ValueError(
                                f"节点修改已安全取消：仍有在途发送的执行者存活（{old_wxid} → {new_wxid}），"
                                "无法确认其已停止。超时不等于发送已停止，为保护在途发送不被重复执行，"
                                "本次修改未生效（节点配置未变化，修改锁已释放）。"
                                "请等待在途发送安全完成后再重试修改。")
                logger.warning("节点修改：在途发送等待超时，%s 条失联任务转人工核验", converted)
            # ③ 提交变更（单事务：配置+档案+清扫+删锁）
            with self.db.transaction() as c:
                cur = c.execute("""UPDATE app_settings SET value=?,updated_at=CURRENT_TIMESTAMP
                    WHERE key=? AND json_extract(value,'$.wxid')=? AND json_extract(value,'$.state')='configured'""",
                                (json.dumps({"wxid": new_wxid, "state": STATE_CONFIGURED,
                                             "configured_at": _now_str(),
                                             "version": node["version"] + 1}, ensure_ascii=False),
                                 NODE_CONFIG_KEY, old_wxid))
                if cur.rowcount == 0:
                    raise ValueError("节点状态在修改期间已变化（并发保护），本次修改未生效，请刷新后重试")
                self._append_log_conn(c, "修改节点", old_wxid, new_wxid, STATE_CONFIGURED,
                                      "用户修改唯一节点 wxid（已二次确认；在途发送已安全完成或转核验）")
                existing = c.execute("SELECT id FROM wx_accounts WHERE wxid=?", (new_wxid,)).fetchone()
                if existing:
                    c.execute("""UPDATE wx_accounts SET display_name=?,note=?,enabled=1,
                        updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                              (display_name.strip(), note.strip(), existing["id"]))
                else:
                    c.execute("""INSERT INTO wx_accounts(wxid,display_name,enabled,note,instance_tag)
                        VALUES(?,?,1,?,'')""", (new_wxid, display_name.strip(), note.strip()))
                # 旧节点档案停用保留（不删除）；新节点启用
                c.execute("UPDATE wx_accounts SET enabled=0,updated_at=CURRENT_TIMESTAMP WHERE wxid!=?", (new_wxid,))
                # 原子清扫：不匹配的未完成任务 → failed（终态不受影响；在途已转核验）
                reason = f"节点已变更（{old_wxid} → {new_wxid}），任务 wxid 与新节点不匹配，停止执行"
                cur = c.execute("""UPDATE tasks SET status='failed', last_error=?, updated_at=CURRENT_TIMESTAMP
                    WHERE status IN ('pending','retry_wait') AND COALESCE(TRIM(wxid),'')!=?""",
                                (reason, new_wxid))
                swept = cur.rowcount
                c.execute("DELETE FROM app_settings WHERE key=?", (NODE_CHANGE_LOCK_KEY,))
        except Exception:
            # 任何异常都释放修改锁（锁不是数据，删除不影响历史任务/日志）
            with self.db.transaction() as c:
                c.execute("DELETE FROM app_settings WHERE key=?", (NODE_CHANGE_LOCK_KEY,))
            raise
        logger.info("节点修改：%s → %s（version=%s）；清扫不匹配未完成任务 %s 条（已完成不受影响）",
                    old_wxid, new_wxid, node["version"] + 1, swept)
        return {"node": self.get_node(), "swept": swept, "from_wxid": old_wxid}

    def confirm_pending(self, account_id: int) -> dict:
        """多账号待确认时用户明确选定唯一节点。其余账号停用保留（不删除），同事务原子。"""
        node = self.get_node()
        if node["state"] != STATE_PENDING:
            raise ValueError("当前不处于待确认状态，无需选择历史账号")
        with self.db.transaction() as c:
            if _change_lock_exists(c):
                raise ValueError("节点修改正在进行中，本次确认被拒绝（并发协调保护），请稍后重试")
            row = c.execute("SELECT * FROM wx_accounts WHERE id=?", (account_id,)).fetchone()
            if row is None:
                raise ValueError(f"账号不存在：id={account_id}")
            wxid = row["wxid"]
            cur = c.execute("""UPDATE app_settings SET value=?,updated_at=CURRENT_TIMESTAMP
                WHERE key=? AND json_extract(value,'$.state')='pending_confirm'""",
                            (json.dumps({"wxid": wxid, "state": STATE_CONFIGURED,
                                         "configured_at": _now_str(),
                                         "version": node["version"] + 1}, ensure_ascii=False), NODE_CONFIG_KEY))
            if cur.rowcount == 0:
                raise ValueError("待确认状态已变化（并发确认被拒绝），请刷新后重试")
            c.execute("UPDATE wx_accounts SET enabled=CASE WHEN id=? THEN 1 ELSE 0 END,"
                      "updated_at=CURRENT_TIMESTAMP", (account_id,))
            self._append_log_conn(c, "待确认选定节点", None, wxid, STATE_CONFIGURED,
                                  f"用户从多个历史账号中选定 id={account_id}；其余账号停用保留（未删除）")
        logger.info("待确认已选定节点：%s（id=%s），其余历史账号停用保留", wxid, account_id)
        return self.get_node()

    # ---- 节点信息维护与档案启停（单节点约束管控） ----

    def update_node_info(self, display_name: str, note: str) -> None:
        """修改当前节点的名称/备注（不改 wxid，不绕过单节点限制）。"""
        node = self.get_node()
        if node["state"] != STATE_CONFIGURED:
            raise ValueError("本机尚未配置节点")
        with self.db.transaction() as c:
            c.execute("""UPDATE wx_accounts SET display_name=?,note=?,updated_at=CURRENT_TIMESTAMP
                WHERE wxid=?""", (display_name.strip(), note.strip(), node["wxid"]))
        logger.info("节点信息已更新：%s", node["wxid"])

    def set_account_enabled(self, account_id: int, enabled: bool) -> None:
        """档案启停：禁止停用当前节点（否则执行隐式停摆）；待确认期间禁止一切启停。"""
        node = self.get_node()
        if node["state"] == STATE_PENDING:
            raise ValueError("节点待确认期间禁止启停操作，请先选定唯一节点")
        with self.db.transaction() as c:
            row = c.execute("SELECT * FROM wx_accounts WHERE id=?", (account_id,)).fetchone()
            if row is None:
                raise ValueError(f"账号不存在：id={account_id}")
            if node["state"] == STATE_CONFIGURED and row["wxid"] == node["wxid"] and not enabled:
                raise ValueError("不能停用当前节点 wxid；如需停止执行请修改节点配置")
            c.execute("UPDATE wx_accounts SET enabled=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                      (int(enabled), account_id))
        logger.info("账号档案%s：id=%s", "启用" if enabled else "停用", account_id)