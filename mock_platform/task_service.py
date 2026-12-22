"""模拟平台任务业务逻辑（TP-API-001，模拟专用）。

封装数据访问 + 故障注入。故障注入仅用于异常测试（401/403/404/429/500/
超时/坏JSON/缺字段/分页不完整/增量重复），全部标注模拟专用，真实平台
错误语义待正式文档确定。故障按次数限定，触发后自动复位。
"""
import json
import threading
from pathlib import Path

from .data_store import MockDataStore, now_iso

FIXTURES_PATH = Path(__file__).parent / "fixtures" / "tasks.json"

# 故障类型 → (HTTP状态码, 错误码, 说明)。timeout/bad_json 特殊处理。
FAULT_TYPES = {
    "unauthorized": (401, "unauthorized", "API Key 错误（模拟故障注入）"),
    "forbidden": (403, "forbidden", "权限不足（模拟故障注入）"),
    "not_found": (404, "not_found", "任务不存在（模拟故障注入）"),
    "rate_limited": (429, "rate_limited", "请求频率超限（模拟故障注入）"),
    "server_error": (500, "server_error", "服务内部错误（模拟故障注入）"),
    "unavailable": (503, "unavailable", "服务暂时不可用（模拟故障注入）"),
    "timeout": (None, "timeout", "网络超时（模拟故障注入：挂起不响应）"),
    "bad_json": (200, "bad_json", "JSON 格式错误（模拟故障注入：返回非法JSON）"),
    "missing_field": (200, "missing_field", "必填字段缺失（模拟故障注入：剔除首条任务 wxid 字段）"),
    "incomplete_page": (200, "incomplete_page", "分页数据不完整（模拟故障注入：截断首页数据）"),
    "duplicate_incremental": (200, "duplicate_incremental", "增量重复返回（模拟故障注入：忽略增量游标返回全量）"),
}


class FaultInjector:
    """次数限定的故障注入器（线程安全）。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._remaining = {}   # fault_type -> 剩余次数
        self._hang_seconds = 30.0

    def arm(self, fault_type: str, times: int = 1, hang_seconds: float = None):
        if fault_type not in FAULT_TYPES:
            raise ValueError(f"未知故障类型：{fault_type}")
        times = max(1, int(times))
        with self._lock:
            self._remaining[fault_type] = times
            if hang_seconds is not None:
                self._hang_seconds = max(0.1, float(hang_seconds))

    def clear(self):
        with self._lock:
            self._remaining.clear()

    def consume(self, fault_type: str) -> bool:
        """若该故障已布置且剩余次数>0，消耗一次并返回 True。"""
        with self._lock:
            n = self._remaining.get(fault_type, 0)
            if n > 0:
                self._remaining[fault_type] = n - 1
                return True
            return False

    def active(self) -> dict:
        with self._lock:
            return {k: v for k, v in self._remaining.items() if v > 0}

    @property
    def hang_seconds(self) -> float:
        with self._lock:
            return self._hang_seconds


class MockTaskService:
    """模拟平台业务入口：任务 CRUD/状态/分页/增量 + 故障注入。"""

    def __init__(self, db_path=":memory:", fixtures_path=None):
        self.store = MockDataStore(db_path)
        self.faults = FaultInjector()
        self._fixtures_path = Path(fixtures_path) if fixtures_path else FIXTURES_PATH

    def load_fixtures(self) -> int:
        data = json.loads(self._fixtures_path.read_text(encoding="utf-8"))
        tasks = data["tasks"] if isinstance(data, dict) else data
        return self.store.reset(tasks)

    def reset(self) -> int:
        """重置为 fixtures 初始数据并清除故障（模拟专用管理操作）。"""
        self.faults.clear()
        return self.load_fixtures()

    # ---- 查询 ----
    def list_tasks(self, page=1, page_size=10, updated_since=None):
        rows, total, page, page_size, total_pages = self.store.list_tasks(
            page=page, page_size=page_size, updated_since=updated_since)
        if self.faults.consume("missing_field"):
            rows = [dict(r) for r in rows]
            if rows:
                rows[0].pop("wxid", None)  # 首条剔除必填字段（异常测试）
        if self.faults.consume("incomplete_page"):
            rows = rows[:1]  # 截断分页数据（total 保持原值，制造不完整）
        if self.faults.consume("duplicate_incremental") and updated_since:
            # 忽略增量游标，重复返回全量（客户端去重必须兜住）
            rows, total, page, page_size, total_pages = self.store.list_tasks(
                page=page, page_size=page_size, updated_since=None)
        return {"tasks": rows, "total": total, "page": page,
                "page_size": page_size, "total_pages": total_pages}

    def get_task(self, external_task_id: str):
        return self.store.get_task(external_task_id)

    # ---- 变更 ----
    def create_task(self, data: dict):
        return self.store.create_task(data)

    def update_task(self, external_task_id: str, changes: dict):
        return self.store.update_task(external_task_id, changes)

    def set_status(self, external_task_id: str, status: str):
        return self.store.set_status(external_task_id, status)

    def delete_task(self, external_task_id: str) -> bool:
        return self.store.delete_task(external_task_id)

    def close(self):
        self.store.close()