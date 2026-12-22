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
from ..migrations import NODE_CONFIG_KEY, NODE_CHANGE_LOG_KEY
from .account_service import AccountRepository, AccountService

logger = logging.getLogger(__name__)

STATE_UNCONFIGURED = "unconfigured"
STATE_CONFIGURED = "configured"
STATE_PENDING = "pending_confirm"

def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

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
        """当前节点配置 {wxid, state, configured_at}；键缺失时视为未配置（防御）。"""
        with self.db.transaction() as c:
            row = c.execute("SELECT value FROM app_settings WHERE key=?", (NODE_CONFIG_KEY,)).fetchone()
        if row is None:
            return {"wxid": "", "state": STATE_UNCONFIGURED, "configured_at": None}
        try:
            data = json.loads(row["value"])
        except (ValueError, TypeError):
            logger.error("node_config 值损坏，按未配置处理")
            return {"wxid": "", "state": STATE_UNCONFIGURED, "configured_at": None}
        return {"wxid": data.get("wxid") or "", "state": data.get("state") or STATE_UNCONFIGURED,
                "configured_at": data.get("configured_at")}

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

    def _write_config(self, conn, wxid: str, state: str, operation: str,
                      from_wxid: Optional[str], detail: str) -> None:
        """同一事务内写 node_config + 追加变更日志（调用方保证 conn 在事务中）。"""
        config = {"wxid": wxid, "state": state, "configured_at": _now_str() if wxid else None}
        conn.execute("""INSERT INTO app_settings(key,value) VALUES(?,?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=CURRENT_TIMESTAMP""",
                     (NODE_CONFIG_KEY, json.dumps(config, ensure_ascii=False)))
        row = conn.execute("SELECT value FROM app_settings WHERE key=?", (NODE_CHANGE_LOG_KEY,)).fetchone()
        try:
            entries = json.loads(row["value"]) if row else []
        except (ValueError, TypeError):
            entries = []
        entries.append({"time": _now_str(), "operation": operation, "from_wxid": from_wxid,
                        "to_wxid": wxid or None, "result": state, "detail": detail})
        conn.execute("""INSERT INTO app_settings(key,value) VALUES(?,?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=CURRENT_TIMESTAMP""",
                     (NODE_CHANGE_LOG_KEY, json.dumps(entries, ensure_ascii=False)))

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
        config = {"wxid": wxid, "state": STATE_CONFIGURED, "configured_at": _now_str()}
        with self.db.transaction() as c:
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

    def change_node(self, new_wxid: str, display_name: str = "", note: str = "") -> dict:
        """修改节点 wxid（UI 层负责二次确认）。单事务写配置+日志，随后清扫不匹配未完成任务。

        清扫为单条条件 UPDATE：仅 pending/retry_wait 且 wxid 不匹配（含空/NULL/空格）→ failed；
        绝不触碰 sending（原状态机并发保护）与已完成任务；不删除任何历史记录。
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
        with self.db.transaction() as c:
            self._write_config(c, new_wxid, STATE_CONFIGURED, "修改节点", old_wxid,
                               "用户修改唯一节点 wxid（已二次确认）")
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
            # 原子清扫：不匹配的未完成任务 → failed（sending/终态不受影响）
            reason = f"节点已变更（{old_wxid} → {new_wxid}），任务 wxid 与新节点不匹配，停止执行"
            cur = c.execute("""UPDATE tasks SET status='failed', last_error=?, updated_at=CURRENT_TIMESTAMP
                WHERE status IN ('pending','retry_wait') AND COALESCE(TRIM(wxid),'')!=?""",
                            (reason, new_wxid))
            swept = cur.rowcount
        logger.info("节点修改：%s → %s；清扫不匹配未完成任务 %s 条（sending/已完成不受影响）",
                    old_wxid, new_wxid, swept)
        return {"node": self.get_node(), "swept": swept, "from_wxid": old_wxid}

    def confirm_pending(self, account_id: int) -> dict:
        """多账号待确认时用户明确选定唯一节点。其余账号停用保留（不删除），同事务原子。"""
        node = self.get_node()
        if node["state"] != STATE_PENDING:
            raise ValueError("当前不处于待确认状态，无需选择历史账号")
        with self.db.transaction() as c:
            row = c.execute("SELECT * FROM wx_accounts WHERE id=?", (account_id,)).fetchone()
            if row is None:
                raise ValueError(f"账号不存在：id={account_id}")
            wxid = row["wxid"]
            cur = c.execute("""UPDATE app_settings SET value=?,updated_at=CURRENT_TIMESTAMP
                WHERE key=? AND json_extract(value,'$.state')='pending_confirm'""",
                            (json.dumps({"wxid": wxid, "state": STATE_CONFIGURED,
                                         "configured_at": _now_str()}, ensure_ascii=False), NODE_CONFIG_KEY))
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