import sqlite3
from contextlib import contextmanager
from pathlib import Path
from .config import DB_PATH

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS tasks (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 external_task_id TEXT UNIQUE,
 wxid TEXT NOT NULL DEFAULT '',
 group_name TEXT NOT NULL,
 message TEXT NOT NULL,
 scheduled_at TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending',
 source TEXT NOT NULL DEFAULT 'manual',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 retry_count INTEGER NOT NULL DEFAULT 0,
 next_retry_at TEXT,
 last_error TEXT,
 claimed_at TEXT,
 review_reason TEXT,
 -- 0.1.6 v6（TP-016）：外部任务标准字段（历史库经迁移补列，默认值保持旧行为）
 title TEXT NOT NULL DEFAULT '',
 external_status TEXT NOT NULL DEFAULT 'pending',
 external_created_at TEXT,
 external_updated_at TEXT,
 synced_at TEXT,
 sync_error TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_status_time ON tasks(status, scheduled_at);
CREATE INDEX IF NOT EXISTS idx_tasks_retry ON tasks(status, next_retry_at);
CREATE TABLE IF NOT EXISTS send_logs (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 task_id INTEGER,
 success INTEGER NOT NULL,
 detail TEXT NOT NULL,
 simulated INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 attempt INTEGER,
 execution_id INTEGER,
 external_task_id TEXT,
 FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS app_settings (
 key TEXT PRIMARY KEY,
 value TEXT NOT NULL,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS wx_accounts (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 wxid TEXT UNIQUE NOT NULL,
 display_name TEXT NOT NULL DEFAULT '',
 enabled INTEGER NOT NULL DEFAULT 1,
 note TEXT NOT NULL DEFAULT '',
 instance_tag TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
-- 0.1.5 v4：发送执行记录（幂等基础）。UNIQUE(task_id,attempt) 防重复调度重复授权；
-- 部分唯一索引保证同一任务同时至多一个在途执行（authorized/sending）。
CREATE TABLE IF NOT EXISTS send_executions (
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
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_exec_inflight ON send_executions(task_id)
 WHERE status IN ('authorized','sending');
CREATE INDEX IF NOT EXISTS idx_exec_external ON send_executions(external_task_id);
-- 0.1.5 v4：发送授权租约。released_at IS NULL 即活跃租约；
-- 节点修改必须等待活跃租约安全完成或转人工核验，不得绕过在途发送保护。
-- 0.1.5 v5（复审 P0-2）：heartbeat_at 执行者存活心跳；fence_token 隔离令牌
-- （接管时轮换，被接管旧执行者凭旧令牌无法续租/覆盖新状态）。
CREATE TABLE IF NOT EXISTS send_leases (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 task_id INTEGER NOT NULL,
 execution_id INTEGER NOT NULL,
 node_wxid TEXT NOT NULL,
 node_version INTEGER NOT NULL DEFAULT 1,
 acquired_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 released_at TEXT,
 release_reason TEXT,
 heartbeat_at TEXT,
 fence_token TEXT,
 FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE,
 FOREIGN KEY(execution_id) REFERENCES send_executions(id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_lease_active ON send_leases(task_id)
 WHERE released_at IS NULL;
-- 0.1.5 v4：人工核验日志（时间/操作/结果/原因，追加式，不删除）。
CREATE TABLE IF NOT EXISTS review_logs (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 task_id INTEGER NOT NULL,
 execution_id INTEGER,
 action TEXT NOT NULL,
 reason TEXT NOT NULL,
 result TEXT NOT NULL,
 operator TEXT NOT NULL DEFAULT 'user',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
);
-- 0.1.6 v6（TP-016）：外部任务十字段标准快照（追溯用）。raw_json 仅存脱敏摘要，
-- 不得包含 API Key 等凭据；external_task_id UNIQUE 与 tasks 去重键一致。
CREATE TABLE IF NOT EXISTS task_external_meta (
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
);
-- 0.1.6 v6（TP-016）：外部状态变化日志（来源/时间/前后状态/原因，追加式不删除）。
CREATE TABLE IF NOT EXISTS sync_status_logs (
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
);
CREATE INDEX IF NOT EXISTS idx_sync_status_task ON sync_status_logs(task_id);
-- TP-SET-001 v8：配置变更审计（键/分类/变更前后掩码值/结果/时间，追加式不删除）。
CREATE TABLE IF NOT EXISTS config_change_logs (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 key TEXT NOT NULL,
 category TEXT NOT NULL DEFAULT 'general',
 from_value TEXT NOT NULL DEFAULT '',
 to_value TEXT NOT NULL DEFAULT '',
 result TEXT NOT NULL DEFAULT 'success',
 detail TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_config_change_key ON config_change_logs(key);
-- TP-NOTIFY-001 v9：应用内/系统通知记录（追加式；敏感内容入库前已脱敏截断）。
CREATE TABLE IF NOT EXISTS notifications (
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
);
CREATE INDEX IF NOT EXISTS idx_notify_status ON notifications(status, id);
CREATE INDEX IF NOT EXISTS idx_notify_dedup ON notifications(dedup_key, created_at);
"""

class Database:
    def __init__(self, path: Path = DB_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self):
        # timeout=5 秒：多线程/多实例并发写时等待写锁而非立即报 database is locked
        conn = sqlite3.connect(self.path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    @contextmanager
    def transaction(self):
        """事务上下文：正常提交、异常回滚，退出时始终关闭连接（修复连接泄漏）。"""
        conn = self.connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self):
        from .migrations import apply_migrations
        with self.transaction() as conn:
            apply_migrations(conn, SCHEMA)
