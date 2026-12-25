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
- v4（0.1.5）：发送安全与幂等基础。新表 send_executions（执行记录，
  UNIQUE(task_id,attempt) 防重复授权）、send_leases（发送授权租约）、
  review_logs（人工核验日志）；tasks 增列 review_reason；send_logs 增列
  execution_id/external_task_id 并回填历史日志的 external_task_id（只补空值）。
  node_config JSON 补 version 版本标识（旧值无 version 视为 1，节点变更后递增）。
  全部 ADD COLUMN / CREATE TABLE / 补值 DML，不修改、不删除任何既有行。
- v5（0.1.5 复审修复）：send_leases 增列 heartbeat_at（执行者存活心跳）与
  fence_token（隔离令牌）。活跃租约回填 heartbeat_at=acquired_at（视为刚续约，
  避免升级瞬间误判失联）；历史已释放租约与全部任务/日志不改动。只增不改不删。
- v6（0.1.6 TP-016）：外部平台任务同步基础。新表 task_external_meta（外部任务
  十字段标准快照，external_task_id UNIQUE，原始报文仅存脱敏摘要）、
  sync_status_logs（外部状态变化日志：来源/时间/前后状态/原因）；
  app_settings 补播 api_config / api_task_group_config 默认 JSON 键（已存在不覆盖）。
  tasks/send_logs/send_executions/review_logs 一律不动。只增不改不删。
- v7（0.1.7 TP-ENG-001-R1）：调度引擎状态扩展（cancelled/intercepted），无 DDL。
- v8（TP-SET-001）：新表 config_change_logs（配置变更审计）；补播 log_level 默认键。
- v9（TP-NOTIFY-001）：新表 notifications（应用内/系统通知记录，追加式，
  入库前已脱敏截断）；app_settings 补播 notify_config 默认 JSON 键（已存在不覆盖）。
  既有表与数据一律不动。只增不改不删。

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

from .time_utils import business_now_str

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 9

# 节点配置存储约定（0.1.4）：app_settings 单键 JSON，一次 UPSERT 原子写入，
# 避免多键分写造成崩溃后半配置态。state: unconfigured/configured/pending_confirm。
# 0.1.5：JSON 增加 version 字段（节点版本标识，发送授权快照用，变更时递增）。
NODE_CONFIG_KEY = "node_config"
NODE_CHANGE_LOG_KEY = "node_change_log"
# 0.1.5：节点修改互斥锁（单键 JSON）。存在即表示节点修改进行中，
# 发送授权拒绝启动新发送；修改完成同事务删除；崩溃遗留由恢复扫描清除。
NODE_CHANGE_LOCK_KEY = "node_change_lock"

def _now_str() -> str:
    # TP-INT-001 P1：节点配置/变更日志时间戳与 node_service 同口径（Asia/Shanghai），
    # 存储仍为 naive "%Y-%m-%dT%H:%M:%S"（语义＝北京墙上时间），schema 不变。
    return business_now_str()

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

def _migrate_3_to_4(conn: sqlite3.Connection) -> None:
    """v3→v4：发送执行记录/租约/核验日志表 + 新列 + 节点版本标识。

    只增不改不删：历史任务/日志/账号原样保留；历史 send_logs 仅回填
    external_task_id 空值（可追溯外部任务标识），不改动任何既有字段值。
    """
    task_cols = _table_columns(conn, "tasks")
    if "review_reason" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN review_reason TEXT")
    log_cols = _table_columns(conn, "send_logs")
    if "execution_id" not in log_cols:
        conn.execute("ALTER TABLE send_logs ADD COLUMN execution_id INTEGER")
    if "external_task_id" not in log_cols:
        conn.execute("ALTER TABLE send_logs ADD COLUMN external_task_id TEXT")
    conn.execute("""CREATE TABLE IF NOT EXISTS send_executions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL,
        external_task_id TEXT,
        attempt INTEGER NOT NULL,
        node_wxid TEXT NOT NULL,
        node_version INTEGER NOT NULL DEFAULT 1,
        claim_token TEXT,
        idempotency_key TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'authorized',
        simulated INTEGER NOT NULL DEFAULT 1,
        detail TEXT NOT NULL DEFAULT '',
        started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        finished_at TEXT,
        UNIQUE(task_id, attempt),
        FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
    )""")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_exec_inflight ON send_executions(task_id)"
                 " WHERE status IN ('authorized','sending')")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_exec_external ON send_executions(external_task_id)")
    conn.execute("""CREATE TABLE IF NOT EXISTS send_leases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL,
        execution_id INTEGER NOT NULL,
        node_wxid TEXT NOT NULL,
        node_version INTEGER NOT NULL DEFAULT 1,
        acquired_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        released_at TEXT,
        release_reason TEXT,
        FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE,
        FOREIGN KEY(execution_id) REFERENCES send_executions(id) ON DELETE CASCADE
    )""")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_lease_active ON send_leases(task_id)"
                 " WHERE released_at IS NULL")
    conn.execute("""CREATE TABLE IF NOT EXISTS review_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL,
        execution_id INTEGER,
        action TEXT NOT NULL,
        reason TEXT NOT NULL,
        result TEXT NOT NULL,
        operator TEXT NOT NULL DEFAULT 'user',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
    )""")
    # 历史日志回填外部任务标识（仅补空值，不改不删既有数据）
    conn.execute("""UPDATE send_logs SET external_task_id=(
            SELECT t.external_task_id FROM tasks t WHERE t.id=send_logs.task_id)
        WHERE external_task_id IS NULL AND task_id IS NOT NULL""")
    # node_config 补 version 版本标识（无 version 视为 1；纯补值，其余字段原样保留）
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (NODE_CONFIG_KEY,)).fetchone()
    if row is not None:
        try:
            data = json.loads(row["value"])
        except (ValueError, TypeError):
            data = None
        if isinstance(data, dict) and "version" not in data:
            data["version"] = 1
            conn.execute("UPDATE app_settings SET value=?,updated_at=CURRENT_TIMESTAMP WHERE key=?",
                         (json.dumps(data, ensure_ascii=False), NODE_CONFIG_KEY))
    logger.info("迁移 v3→v4 完成：执行记录/租约/核验日志表、review_reason、日志外部标识回填、节点版本标识（既有数据保留）")

def _migrate_4_to_5(conn: sqlite3.Connection) -> None:
    """v4→v5（复审 P0-2）：租约心跳与隔离令牌。只增列/补空值，不删改既有行。

    活跃租约（released_at IS NULL）回填 heartbeat_at=acquired_at：升级瞬间
    视为刚续约，由执行者后续心跳接管或恢复扫描按超时判定，不误判失联。
    历史已释放租约 heartbeat_at 保持 NULL（无执行者，无需心跳）。
    """
    lease_cols = _table_columns(conn, "send_leases")
    if "heartbeat_at" not in lease_cols:
        conn.execute("ALTER TABLE send_leases ADD COLUMN heartbeat_at TEXT")
    if "fence_token" not in lease_cols:
        conn.execute("ALTER TABLE send_leases ADD COLUMN fence_token TEXT")
    conn.execute("""UPDATE send_leases SET heartbeat_at=acquired_at
        WHERE released_at IS NULL AND heartbeat_at IS NULL""")
    logger.info("迁移 v4→v5 完成：租约 heartbeat_at/fence_token（活跃租约回填心跳，既有数据保留）")

# 0.1.6 TP-016：外部平台配置存储约定（app_settings 单键 JSON，原子写入）。
# api_config 含 API Key：明文存储（Windows 凭据安全存储仅预留，未实现，见交付文档），
# 日志/异常/界面展示一律脱敏，绝不写入 Git。
API_CONFIG_KEY = "api_config"
API_TASK_GROUP_CONFIG_KEY = "api_task_group_config"

API_CONFIG_DEFAULT = {
    "base_url": "",
    "api_key": "",
    "auto_sync_enabled": True,
    "connection_state": "unconfigured",  # unconfigured / mock_only（无真实接口资料，不得伪造 connected）
    "last_sync_at": None,
    "last_sync_result": None,
    "last_sync_error": None,
    # TP-API-001（0.1.8）：API 模式与增量同步游标（JSON 内扩展键，零迁移；
    # 旧库缺键由 ApiConfigService.get_config 兜底）。真实模式未完成适配前禁止启用。
    "api_mode": "mock",
    "incremental_cursor": None,
}
API_TASK_GROUP_CONFIG_DEFAULT = {
    "enabled": False,
    "default_group_name": "",
    "mapping_ready": False,   # 群名称映射规则尚未建立：外部群名不得自动等同实际企微群名
    "mappings": {},           # 预留：外部群名 -> 实际企微群名（后续阶段实现管理界面）
}

def _seed_setting_if_absent(conn: sqlite3.Connection, key: str, default: dict) -> None:
    """幂等补播配置键：已存在一律不覆盖（保护用户后来的配置）。"""
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    if row is not None:
        return
    conn.execute("INSERT INTO app_settings(key,value) VALUES(?,?)",
                 (key, json.dumps(default, ensure_ascii=False)))

def _seed_setting_raw_if_absent(conn: sqlite3.Connection, key: str, value: str) -> None:
    """幂等补播纯字符串配置键（TP-SET-001）：与 set_setting 写入口径一致，不做 JSON 序列化。"""
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    if row is not None:
        return
    conn.execute("INSERT INTO app_settings(key,value) VALUES(?,?)", (key, value))


# TP-SXJOB-FILTER-001（0.2.1）：sxjob 筛选条件持久化键（app_settings 单键
# JSON，notify_config 同惯例）。不升 SCHEMA_VERSION、零 DDL：仅幂等补播默认键。
SXJOB_FILTER_CONFIG_KEY = "sxjob_filter_config"


def _seed_sxjob_filter_config(conn: sqlite3.Connection) -> None:
    """幂等补播 sxjob 筛选配置默认键。默认值单一来源=服务层
    default_filter_config()（惰性 import 避免迁移→服务→适配器→仓储→数据库
    的模块环）；已存在一律不覆盖（保护用户已保存的条件）。"""
    from .services.job_filter_service import default_filter_config
    _seed_setting_if_absent(conn, SXJOB_FILTER_CONFIG_KEY, default_filter_config())

def _migrate_5_to_6(conn: sqlite3.Connection) -> None:
    """v5→v6（TP-016）：外部平台任务同步基础。只增不改不删。

    - tasks 增列：title/external_status/external_created_at/external_updated_at/
      synced_at/sync_error（历史任务默认值补齐，行为不变：external_status 默认
      pending 不影响既有调度——调度只认本地 status）。
    - 新表 task_external_meta：外部任务十字段标准快照 + 脱敏原始报文摘要，
      external_task_id UNIQUE 与 tasks 去重键一致，便于追溯。
    - 新表 sync_status_logs：外部状态变化日志（来源/时间/前后状态/原因）。
    - app_settings 补播 api_config / api_task_group_config 默认键（已存在不覆盖）。
    历史任务、发送日志、执行记录、核验记录、租约一律不动。
    """
    task_cols = _table_columns(conn, "tasks")
    for col, ddl in (
        ("title", "ALTER TABLE tasks ADD COLUMN title TEXT NOT NULL DEFAULT ''"),
        ("external_status", "ALTER TABLE tasks ADD COLUMN external_status TEXT NOT NULL DEFAULT 'pending'"),
        ("external_created_at", "ALTER TABLE tasks ADD COLUMN external_created_at TEXT"),
        ("external_updated_at", "ALTER TABLE tasks ADD COLUMN external_updated_at TEXT"),
        ("synced_at", "ALTER TABLE tasks ADD COLUMN synced_at TEXT"),
        ("sync_error", "ALTER TABLE tasks ADD COLUMN sync_error TEXT"),
    ):
        if col not in task_cols:
            conn.execute(ddl)
    conn.execute("""CREATE TABLE IF NOT EXISTS task_external_meta (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL,
        external_task_id TEXT UNIQUE NOT NULL,
        title TEXT NOT NULL DEFAULT '',
        wxid TEXT NOT NULL DEFAULT '',
        group_name TEXT NOT NULL DEFAULT '',
        message TEXT NOT NULL DEFAULT '',
        scheduled_at TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pending',
        source TEXT NOT NULL DEFAULT 'api',
        external_created_at TEXT,
        external_updated_at TEXT,
        raw_json TEXT NOT NULL DEFAULT '',
        redact_note TEXT NOT NULL DEFAULT '',
        synced_at TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS sync_status_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL,
        external_task_id TEXT,
        source TEXT NOT NULL DEFAULT 'api',
        external_status TEXT NOT NULL,
        from_status TEXT,
        to_status TEXT,
        reason TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sync_status_task ON sync_status_logs(task_id)")
    _seed_setting_if_absent(conn, API_CONFIG_KEY, API_CONFIG_DEFAULT)
    _seed_setting_if_absent(conn, API_TASK_GROUP_CONFIG_KEY, API_TASK_GROUP_CONFIG_DEFAULT)
    logger.info("迁移 v5→v6 完成：外部任务快照/状态日志表、tasks 外部字段、API 与任务群配置默认键（既有数据保留）")

def _migrate_6_to_7(conn: sqlite3.Connection) -> None:
    """v6→v7（TP-ENG-001-R1）：调度引擎状态扩展。

    无 DDL 变更（任务状态为文本字段，直接扩展枚举值 cancelled/intercepted）。
    仅升级版本号，既有数据保留。
    """
    logger.info("迁移 v6→v7 完成：调度引擎状态扩展（cancelled/intercepted，无 DDL 变更，既有数据保留）")

def _migrate_7_to_8(conn: sqlite3.Connection) -> None:
    """v7→v8（TP-SET-001）：统一配置管理。

    新表 config_change_logs（配置变更审计：键/分类/变更前后掩码值/结果/时间）。
    app_settings 补播 log_level 默认键。只增不改不删，既有数据全部保留。
    """
    conn.execute("""CREATE TABLE IF NOT EXISTS config_change_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'general',
        from_value TEXT NOT NULL DEFAULT '',
        to_value TEXT NOT NULL DEFAULT '',
        result TEXT NOT NULL DEFAULT 'success',
        detail TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_config_change_key ON config_change_logs(key)")
    _seed_setting_raw_if_absent(conn, "log_level", "INFO")
    logger.info("迁移 v7→v8 完成：配置变更审计表、log_level 默认键（既有数据保留）")


NOTIFY_CONFIG_KEY = "notify_config"
NOTIFY_CONFIG_DEFAULT = {
    "version": 1,
    "enabled": True,
    "channels": {"in_app": True, "system_tray": True},
    "categories": {
        "sync_error": {"enabled": True, "tray": True},
        "send_success": {"enabled": True, "tray": False},
        "send_failed": {"enabled": True, "tray": True},
        "review_pending": {"enabled": True, "tray": True},
        "license_reminder": {"enabled": True, "tray": True},
        "system_error": {"enabled": True, "tray": True},
    },
    "suppress_window_seconds": 300,
    "rate_limit_per_minute": 6,
    "license_reminder_days": 7,
}

def _migrate_8_to_9(conn: sqlite3.Connection) -> None:
    """v8→v9（TP-NOTIFY-001）：通知机制。

    新表 notifications（通知记录：分类/级别/脱敏标题正文/去重键/渠道/状态/抑制计数）。
    app_settings 补播 notify_config 默认 JSON 键。只增不改不删，既有数据全部保留。
    """
    conn.execute("""CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        category TEXT NOT NULL,
        event_level TEXT NOT NULL DEFAULT 'info',
        title TEXT NOT NULL DEFAULT '',
        body TEXT NOT NULL DEFAULT '',
        dedup_key TEXT NOT NULL,
        channels TEXT NOT NULL DEFAULT '[]',
        status TEXT NOT NULL DEFAULT 'pending',
        extra TEXT NOT NULL DEFAULT '{}',
        suppress_count INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        shown_at TEXT
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_notify_status ON notifications(status, id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_notify_dedup ON notifications(dedup_key, created_at)")
    _seed_setting_if_absent(conn, NOTIFY_CONFIG_KEY, NOTIFY_CONFIG_DEFAULT)
    logger.info("迁移 v8→v9 完成：通知记录表、notify_config 默认键（既有数据保留）")

# 迁移登记处：{目标版本: 迁移函数(conn)}
_MIGRATIONS: dict = {2: _migrate_1_to_2, 3: _migrate_2_to_3, 4: _migrate_3_to_4,
                     5: _migrate_4_to_5, 6: _migrate_5_to_6, 7: _migrate_6_to_7,
                     8: _migrate_7_to_8, 9: _migrate_8_to_9}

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
            # 0.1.6：新库与升级库一致，补播 API/任务群默认配置键（幂等，不覆盖）
            _seed_setting_if_absent(conn, API_CONFIG_KEY, API_CONFIG_DEFAULT)
            _seed_setting_if_absent(conn, API_TASK_GROUP_CONFIG_KEY, API_TASK_GROUP_CONFIG_DEFAULT)
            # TP-SET-001：新库同样补播日志级别默认键（纯字符串，不做 JSON 序列化）
            _seed_setting_raw_if_absent(conn, "log_level", "INFO")
            # TP-NOTIFY-001：新库补播通知配置默认键
            _seed_setting_if_absent(conn, NOTIFY_CONFIG_KEY, NOTIFY_CONFIG_DEFAULT)
            # TP-SXJOB-FILTER-001：新库补播 sxjob 筛选配置默认键
            _seed_sxjob_filter_config(conn)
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
    # TP-SXJOB-FILTER-001：零 schema 迁移，仅对已到当前版本的既有库幂等补播
    # sxjob 筛选配置默认键（幂等：已存在不覆盖，重复打开无副作用）
    _seed_sxjob_filter_config(conn)
    return version