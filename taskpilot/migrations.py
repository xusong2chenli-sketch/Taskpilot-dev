"""数据库 schema 版本化与迁移。

版本历史：
- v1（0.1.0/0.1.1）：初始三表 tasks/send_logs/app_settings。
- v2（0.1.2）：tasks 增列 retry_count/next_retry_at/last_error/claimed_at；
  send_logs 增列 attempt；新表 wx_accounts（wxid 账号管理）。
  全部为 ADD COLUMN / CREATE TABLE，不修改、不删除任何既有列与数据。
- v3（0.1.4）：单机单节点 wxid 规则。**无 DDL 变更**，纯 DML：
  向 app_settings 写入 node_config（JSON 单键原子配置）与 node_change_log。
  历史 wx_accounts：0 条→未配置；1 条→自动迁移为唯一节点（信息保留）；
  多条→待确认（不擅自选择、不删除任何记录，暂停执行等用户确认）。
  历史任务、发送日志、账号记录全部原样保留。

迁移规则：
- 旧库（user_version=0 且有 tasks 表）识别为 v1，先置 1 再逐级迁移（不得跳级）。
- 空库：按最新 SCHEMA 建表后直接置当前版本，并补播 node_config=未配置。
- user_version 高于当前支持版本：拒绝打开，不做任何修改。
- 幂等：重复打开不产生额外变更；迁移函数逐条 execute（不用 executescript，
  避免其隐式提交破坏"DDL+版本号同一事务"）。
"""
import json
import logging
import sqlite3
from datetime import datetime

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 3

# 节点配置存储约定（0.1.4）：app_settings 单键 JSON，一次 UPSERT 原子写入，
# 避免多键分写造成崩溃后半配置态。state: unconfigured/configured/pending_confirm。
NODE_CONFIG_KEY = "node_config"
NODE_CHANGE_LOG_KEY = "node_change_log"

def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

def seed_node_config(conn: sqlite3.Connection, state: str, wxid: str = "",
                     operation: str = "初始化", detail: str = "") -> None:
    """写入节点配置与变更日志（同一连接/事务内，调用方保证原子性）。

    幂等防御：node_config 键已存在时不覆盖（保护用户后来的配置）。
    日志为追加式 JSON 数组，记录时间/操作/前后 wxid/结果，不含敏感凭据。
    """
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (NODE_CONFIG_KEY,)).fetchone()
    if row is not None:
        return
    config = {"wxid": wxid, "state": state, "configured_at": _now_str() if wxid else None}
    conn.execute("INSERT INTO app_settings(key,value) VALUES(?,?)",
                 (NODE_CONFIG_KEY, json.dumps(config, ensure_ascii=False)))
    entry = {"time": _now_str(), "operation": operation, "from_wxid": None,
             "to_wxid": wxid or None, "result": state, "detail": detail}
    conn.execute("INSERT INTO app_settings(key,value) VALUES(?,?)",
                 (NODE_CHANGE_LOG_KEY, json.dumps([entry], ensure_ascii=False)))

class SchemaVersionError(RuntimeError):
    """数据库版本不受当前程序支持时抛出，拒绝继续打开。"""

def get_user_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])

def _has_tasks_table(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone()
    return row is not None

def _table_columns(conn: sqlite3.Connection, table: str) -> set:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}

def _migrate_1_to_2(conn: sqlite3.Connection) -> None:
    """v1→v2：任务重试/认领字段、日志尝试序号、wxid 账号表。只增不改，数据保留。"""
    task_cols = _table_columns(conn, "tasks")
    for col, ddl in (
        ("retry_count", "ALTER TABLE tasks ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0"),
        ("next_retry_at", "ALTER TABLE tasks ADD COLUMN next_retry_at TEXT"),
        ("last_error", "ALTER TABLE tasks ADD COLUMN last_error TEXT"),
        ("claimed_at", "ALTER TABLE tasks ADD COLUMN claimed_at TEXT"),
    ):
        if col not in task_cols:
            conn.execute(ddl)
    log_cols = _table_columns(conn, "send_logs")
    if "attempt" not in log_cols:
        conn.execute("ALTER TABLE send_logs ADD COLUMN attempt INTEGER")
    conn.execute("""CREATE TABLE IF NOT EXISTS wx_accounts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        wxid TEXT UNIQUE NOT NULL,
        display_name TEXT NOT NULL DEFAULT '',
        enabled INTEGER NOT NULL DEFAULT 1,
        note TEXT NOT NULL DEFAULT '',
        instance_tag TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_retry ON tasks(status, next_retry_at)")
    logger.info("迁移 v1→v2 完成：任务重试/认领字段、日志 attempt、wx_accounts 表（既有数据保留）")

def _migrate_2_to_3(conn: sqlite3.Connection) -> None:
    """v2→v3：单机单节点 wxid 配置（纯 DML，无表结构变更，历史数据零删除）。

    三分支：
    - 0 条账号：未配置，提示用户配置唯一节点，配置前禁止任务执行；
    - 1 条账号：无歧义，自动迁移为唯一节点（wxid/名称/备注保留在 wx_accounts）；
    - 多条账号：待确认——不擅自选择、不删除任何记录，暂停执行等用户明确选定。
    迁移结果写入 node_change_log 与应用日志，可追踪。
    """
    accounts = conn.execute("SELECT id,wxid,display_name,enabled FROM wx_accounts ORDER BY id").fetchall()
    if len(accounts) == 0:
        seed_node_config(conn, "unconfigured", operation="升级迁移 v2→v3",
                         detail="历史库无账号记录，节点未配置；配置前禁止任务执行")
        logger.info("迁移 v2→v3：无历史账号，节点状态=未配置（需用户配置唯一节点 wxid）")
    elif len(accounts) == 1:
        a = accounts[0]
        seed_node_config(conn, "configured", wxid=a["wxid"], operation="升级迁移 v2→v3",
                         detail=f"唯一历史账号自动迁移为节点：id={a['id']} 名称={a['display_name']}（信息保留）")
        logger.info("迁移 v2→v3：唯一历史账号 %s 已迁移为节点 wxid（名称/备注保留）", a["wxid"])
    else:
        seed_node_config(conn, "pending_confirm", operation="升级迁移 v2→v3",
                         detail=f"历史存在 {len(accounts)} 个账号，进入待确认状态；"
                                "未擅自选择或删除任何记录，任务执行已暂停，等待用户选定唯一节点")
        logger.warning("迁移 v2→v3：历史 %s 个账号→待确认状态，任务执行暂停，需用户选定唯一节点", len(accounts))

# 迁移登记处：{目标版本: 迁移函数(conn)}
_MIGRATIONS: dict = {2: _migrate_1_to_2, 3: _migrate_2_to_3}

def apply_migrations(conn: sqlite3.Connection, schema_sql: str) -> int:
    """在已连接数据库上执行版本识别与迁移，返回最终 user_version。

    幂等：重复调用不产生额外变更。调用方负责事务与关闭连接。
    """
    version = get_user_version(conn)
    if version > SCHEMA_VERSION:
        raise SchemaVersionError(
            f"数据库版本 {version} 高于当前程序支持的 {SCHEMA_VERSION}，"
            "请升级 TaskPilot 后再打开该数据目录；本次未做任何修改")
    if version == 0:
        if _has_tasks_table(conn):
            # 0.1.0/0.1.1 旧库：结构为 v1，先补 v1 标记，再走逐级迁移（不得直接跳到当前版本）
            logger.info("检测到 v1 旧库，补写版本标记后逐级迁移（数据保留）")
            conn.execute("PRAGMA user_version = 1")
            version = 1
        else:
            # 空库：按最新结构建表，直接置当前版本，并补播节点配置（未配置）
            conn.executescript(schema_sql)
            seed_node_config(conn, "unconfigured", operation="新建数据库",
                             detail="全新数据库，节点未配置；配置前禁止任务执行")
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            logger.info("新建数据库，schema 版本 %s（节点未配置）", SCHEMA_VERSION)
            return SCHEMA_VERSION
    # 逐级迁移
    while version < SCHEMA_VERSION:
        target = version + 1
        migrate = _MIGRATIONS.get(target)
        if migrate is None:
            raise SchemaVersionError(f"缺少从版本 {version} 到 {target} 的迁移脚本")
        migrate(conn)
        conn.execute(f"PRAGMA user_version = {target}")
        version = target
    return version