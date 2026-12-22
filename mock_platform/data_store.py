"""模拟平台独立存储（TP-API-001，模拟专用）。

自带 SQLite 存储，与 TaskPilot 数据库完全分离；TaskPilot 只能通过 HTTP
访问本服务，禁止直接读取本文件对应的数据库。仅依赖标准库。

时间约定：外部平台时间统一 ISO8601 带 +08:00 时区（Asia/Shanghai 本地
时间语义）；TaskPilot 适配器负责转换为本地 naive 存储格式。
"""
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

TZ = timezone(timedelta(hours=8))
TIME_FMT = "%Y-%m-%dT%H:%M:%S%z"

# 模拟平台标准状态（TaskPilot 标准外部状态约定；真实平台状态值待文档确定）
STATUSES = ("pending", "paused", "stopped", "completed", "cancelled")


def now_iso() -> str:
    return datetime.now(TZ).strftime(TIME_FMT)


def canonical_iso(value: str) -> str:
    """统一为 +0800 无冒号格式（与 now_iso 一致）。

    fixtures 用 +08:00 带冒号写法，now_iso 用 %z 无冒号写法；增量游标按
    字符串比较，混合格式会把"等于游标"误判为"大于游标"。入库时统一规范化。"""
    return parse_iso(value).astimezone(TZ).strftime(TIME_FMT)


def parse_iso(value: str) -> datetime:
    """解析带时区 ISO8601；非法抛 ValueError（调用方转 400）。"""
    text = str(value or "").strip()
    if not text:
        raise ValueError("时间为空")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError("时间必须带时区偏移（如 +08:00）")
    return dt


class MockDataStore:
    """线程安全的模拟任务存储（每次操作独立短连接 + 进程内互斥锁）。"""

    def __init__(self, db_path):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        # RLock：create/update 持锁期间会调用 get_task（同线程重入），普通 Lock 会死锁
        self._lock = threading.RLock()
        self._mem_conn = None
        if self.db_path == ":memory:":
            # 内存库：共享单连接（check_same_thread=False + 锁串行化）
            self._mem_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._mem_conn.row_factory = sqlite3.Row
            self._init_schema(self._mem_conn)

    def _connect(self):
        if self._mem_conn is not None:
            return self._mem_conn, False
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn, True

    def _init_schema(self, conn):
        conn.execute("""CREATE TABLE IF NOT EXISTS mock_tasks(
            external_task_id TEXT PRIMARY KEY,
            title TEXT NOT NULL DEFAULT '',
            wxid TEXT,
            group_name TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL DEFAULT '',
            scheduled_at TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted INTEGER NOT NULL DEFAULT 0)""")
        conn.commit()

    def _ensure_schema(self, conn):
        if self._mem_conn is None:
            self._init_schema(conn)

    def reset(self, tasks: list) -> int:
        """清空并载入 fixtures（模拟专用管理操作）。返回载入条数。"""
        with self._lock:
            conn, own = self._connect()
            try:
                self._ensure_schema(conn)
                conn.execute("DELETE FROM mock_tasks")
                for t in tasks:
                    conn.execute(
                        """INSERT INTO mock_tasks(external_task_id,title,wxid,group_name,message,
                               scheduled_at,status,created_at,updated_at,deleted)
                           VALUES(?,?,?,?,?,?,?,?,?,0)""",
                        (t["external_task_id"], t.get("title", ""), t.get("wxid"),
                         t.get("group_name", ""), t.get("message", ""),
                         t.get("scheduled_at", ""), t.get("status", "pending"),
                         canonical_iso(t["created_at"]) if t.get("created_at") else now_iso(),
                         canonical_iso(t["updated_at"]) if t.get("updated_at") else now_iso()))
                conn.commit()
                return len(tasks)
            finally:
                if own:
                    conn.close()

    def list_tasks(self, page=1, page_size=10, updated_since=None, include_deleted=False):
        """分页列表（按 updated_at,external_task_id 稳定排序）。

        updated_since：ISO8601 带时区，返回 updated_at 严格大于该时刻的任务
        （增量同步）；非法时间抛 ValueError。返回 (rows, total, page, page_size, total_pages)。
        """
        since_dt = parse_iso(updated_since) if updated_since else None
        with self._lock:
            conn, own = self._connect()
            try:
                self._ensure_schema(conn)
                sql = "SELECT * FROM mock_tasks"
                params = []
                conds = []
                if not include_deleted:
                    conds.append("deleted=0")
                if since_dt is not None:
                    conds.append("updated_at>?")
                    # 字符串比较对同格式同时区 ISO 有效；统一转 +08:00 格式
                    params.append(since_dt.astimezone(TZ).strftime(TIME_FMT))
                if conds:
                    sql += " WHERE " + " AND ".join(conds)
                total = conn.execute(
                    "SELECT COUNT(*) FROM mock_tasks" + (" WHERE " + " AND ".join(conds) if conds else ""),
                    params).fetchone()[0]
                sql += " ORDER BY updated_at,external_task_id LIMIT ? OFFSET ?"
                rows = [dict(r) for r in conn.execute(sql, params + [page_size, (page - 1) * page_size]).fetchall()]
                total_pages = (total + page_size - 1) // page_size if total else 0
                return rows, total, page, page_size, total_pages
            finally:
                if own:
                    conn.close()

    def get_task(self, external_task_id: str, include_deleted=False):
        with self._lock:
            conn, own = self._connect()
            try:
                self._ensure_schema(conn)
                sql = "SELECT * FROM mock_tasks WHERE external_task_id=?"
                if not include_deleted:
                    sql += " AND deleted=0"
                row = conn.execute(sql, (external_task_id,)).fetchone()
                return dict(row) if row else None
            finally:
                if own:
                    conn.close()

    def create_task(self, data: dict) -> dict:
        """新增任务；external_task_id 重复抛 KeyError（调用方转 409）。"""
        ext = str(data.get("external_task_id", "") or "").strip()
        if not ext:
            raise ValueError("external_task_id 必填")
        status = str(data.get("status", "pending") or "pending").strip().lower()
        if status not in STATUSES:
            raise ValueError(f"status 非法：{status!r}（允许 {STATUSES}）")
        scheduled = str(data.get("scheduled_at", "") or "").strip()
        if scheduled:
            parse_iso(scheduled)  # 校验格式
        now = now_iso()
        with self._lock:
            conn, own = self._connect()
            try:
                self._ensure_schema(conn)
                if conn.execute("SELECT 1 FROM mock_tasks WHERE external_task_id=?", (ext,)).fetchone():
                    raise KeyError(ext)
                conn.execute(
                    """INSERT INTO mock_tasks(external_task_id,title,wxid,group_name,message,
                           scheduled_at,status,created_at,updated_at,deleted)
                       VALUES(?,?,?,?,?,?,?,?,?,0)""",
                    (ext, str(data.get("title", "") or ""), data.get("wxid"),
                     str(data.get("group_name", "") or ""), str(data.get("message", "") or ""),
                     scheduled, status, now, now))
                conn.commit()
                return self.get_task(ext)
            finally:
                if own:
                    conn.close()

    def update_task(self, external_task_id: str, changes: dict):
        """修改任务内容/时间/状态（updated_at 推进）。不存在返回 None。"""
        allowed = {"title", "wxid", "group_name", "message", "scheduled_at", "status"}
        sets, params = [], []
        for key, value in changes.items():
            if key not in allowed:
                raise ValueError(f"不允许修改字段：{key}")
            if key == "status":
                value = str(value or "").strip().lower()
                if value not in STATUSES:
                    raise ValueError(f"status 非法：{value!r}")
            if key == "scheduled_at" and value:
                parse_iso(str(value))
            sets.append(f"{key}=?")
            params.append(value)
        if not sets:
            raise ValueError("没有可修改字段")
        sets.append("updated_at=?")
        params.append(now_iso())
        params.append(external_task_id)
        with self._lock:
            conn, own = self._connect()
            try:
                self._ensure_schema(conn)
                cur = conn.execute(
                    f"UPDATE mock_tasks SET {','.join(sets)} WHERE external_task_id=? AND deleted=0", params)
                conn.commit()
                if cur.rowcount == 0:
                    return None
                return self.get_task(external_task_id)
            finally:
                if own:
                    conn.close()

    def set_status(self, external_task_id: str, status: str):
        if status not in STATUSES:
            raise ValueError(f"status 非法：{status!r}")
        return self.update_task(external_task_id, {"status": status})

    def delete_task(self, external_task_id: str) -> bool:
        """软删除（模拟专用；真实平台删除语义待文档确定）。"""
        with self._lock:
            conn, own = self._connect()
            try:
                self._ensure_schema(conn)
                cur = conn.execute(
                    "UPDATE mock_tasks SET deleted=1,updated_at=? WHERE external_task_id=? AND deleted=0",
                    (now_iso(), external_task_id))
                conn.commit()
                return cur.rowcount > 0
            finally:
                if own:
                    conn.close()

    def close(self):
        if self._mem_conn is not None:
            self._mem_conn.close()
            self._mem_conn = None