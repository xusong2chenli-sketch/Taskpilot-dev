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
 claimed_at TEXT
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
