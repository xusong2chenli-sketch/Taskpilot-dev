"""模拟平台 HTTP 适配器（TP-API-001，0.1.8）。

**通过真实 HTTP 请求**访问 TaskPilot 本地模拟平台（mock_platform 独立
服务），不直接读取模拟服务内部数据库，不在 TaskPilot 内部调用 Mock 数组。
simulated=True：连接的是本地模拟平台，不是真实业务平台。

职责（API 请求与数据转换分离）：
- 分页聚合拉取（page/page_size，跟随 total_pages）；
- 增量同步（updated_since 游标，由 SyncService 持久化并传入）；
- 原始字段 → ExternalTask 标准对象映射（本模拟平台字段名恰与标准字段
  一致；真实平台字段映射必须等正式 OpenAPI 文档在 real_api_adapter 实现）；
- 时区转换：模拟平台 ISO8601 带 +08:00 → 本地 naive "%Y-%m-%dT%H:%M:%S"
  （TaskPilot 存储约定）；非法时间原样透传，由同步引擎记格式错误，不丢批；
- 错误分类映射：401/403→AUTH，404/429/5xx→SERVER，超时/连接失败→NETWORK，
  坏 JSON/结构非法→FORMAT。错误信息不含 API Key。
"""
import json
import logging
import socket
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Optional

from ..models import ExternalTask
from ..services.sync_service import TaskSourceAdapter, SyncError, SyncErrorKind

logger = logging.getLogger(__name__)

PAGE_SIZE = 10
MAX_PAGES = 1000  # 分页死循环保护


def to_local_naive(value) -> str:
    """带时区 ISO8601 → 本地 naive 标准格式；无时区/非法原样返回（引擎记格式错误）。"""
    text = str(value or "").strip()
    if not text:
        return text
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return text
    if dt.tzinfo is None:
        return text  # 存储约定 naive；引擎按两种本地格式校验
    return dt.astimezone().strftime("%Y-%m-%dT%H:%M:%S")


class HttpMockApiAdapter(TaskSourceAdapter):
    """真实 HTTP 调用本地模拟平台的适配器（模拟专用，非真实业务平台）。"""

    name = "mock_http"
    simulated = True
    supports_incremental = True

    def __init__(self, base_url: str, api_key: str, timeout: float = 10.0,
                 page_size: int = PAGE_SIZE):
        self.base_url = str(base_url or "").rstrip("/")
        self._api_key = str(api_key or "")
        self.timeout = float(timeout)
        self.page_size = max(1, min(100, int(page_size)))
        # 本轮拉取到的最大 updated_at（原始带时区格式），供 SyncService 持久化游标
        self.last_max_updated_at: Optional[str] = None

    # ---- HTTP 基础 ----
    def _request(self, method: str, path: str, params: dict = None,
                 body: dict = None, auth: bool = True) -> dict:
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json"}
        if auth:
            headers["X-API-Key"] = self._api_key
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                payload = json.loads(e.read().decode("utf-8", errors="replace"))
                detail = str(payload.get("error", {}).get("message", ""))
            except Exception:
                pass
            if e.code in (401, 403):
                kind = SyncErrorKind.AUTH
            else:
                kind = SyncErrorKind.SERVER
            # 错误信息只含状态码与服务端 message（服务端保证不含 Key）
            raise SyncError(kind, f"HTTP {e.code}：{detail or '服务端错误'}") from None
        except (socket.timeout, TimeoutError) as e:
            raise SyncError(SyncErrorKind.NETWORK, f"网络超时（{self.timeout} 秒）") from None
        except urllib.error.URLError as e:
            reason = getattr(e, "reason", e)
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise SyncError(SyncErrorKind.NETWORK, f"网络超时（{self.timeout} 秒）") from None
            raise SyncError(SyncErrorKind.NETWORK, f"网络错误：{reason}") from None
        except OSError as e:
            raise SyncError(SyncErrorKind.NETWORK, f"网络错误：{e}") from None
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise SyncError(SyncErrorKind.FORMAT, "服务端返回非法 JSON（无法解析）") from None
        if not isinstance(payload, dict):
            raise SyncError(SyncErrorKind.FORMAT, "服务端响应结构非法（不是 JSON 对象）")
        return payload

    def health_check(self) -> dict:
        """健康检查 + 鉴权探测（测试连接用，真实 HTTP 请求）。

        返回 {"ok", "message", "simulated"}；ok=True 仅表示本地模拟平台
        可达且 Key 通过，不代表真实业务平台连通。"""
        try:
            health = self._request("GET", "/health", auth=False)
        except SyncError as e:
            return {"ok": False, "simulated": True,
                    "message": f"模拟平台不可达：{e}（请确认模拟服务已启动、地址正确）"}
        if health.get("status") != "ok":
            return {"ok": False, "simulated": True, "message": "模拟平台健康检查未通过"}
        try:
            self._request("GET", "/api/v1/tasks", params={"page": 1, "page_size": 1})
        except SyncError as e:
            if e.kind == SyncErrorKind.AUTH:
                return {"ok": False, "simulated": True,
                        "message": f"模拟平台可达，但鉴权失败：{e}（请核对 API Key）"}
            return {"ok": False, "simulated": True, "message": f"模拟平台鉴权探测失败：{e}"}
        return {"ok": True, "simulated": True,
                "message": "模拟平台可达，API Key 鉴权通过（当前连接的是 TaskPilot 本地模拟平台，"
                           "不是真实业务平台；真实接口未接入）"}

    # ---- 拉取与转换 ----
    def fetch_tasks(self, updated_since: Optional[str] = None) -> list[dict]:
        """分页聚合拉取；updated_since 非空时增量拉取。失败抛 SyncError。"""
        records: list[dict] = []
        max_updated: Optional[str] = None
        page = 1
        while page <= MAX_PAGES:
            params = {"page": page, "page_size": self.page_size}
            if updated_since:
                params["updated_since"] = updated_since
            payload = self._request("GET", "/api/v1/tasks", params=params)
            tasks = payload.get("tasks")
            if not isinstance(tasks, list):
                raise SyncError(SyncErrorKind.FORMAT, "任务列表响应缺少 tasks 数组")
            for raw in tasks:
                if not isinstance(raw, dict):
                    # 单条结构异常不丢批：透传空记录由引擎记格式错误
                    records.append({})
                    continue
                records.append(self._map_record(raw))
                upd = str(raw.get("updated_at") or "")
                if upd and (max_updated is None or upd > max_updated):
                    max_updated = upd
            total_pages = payload.get("total_pages")
            if not isinstance(total_pages, int) or page >= total_pages or not tasks:
                break
            page += 1
        self.last_max_updated_at = max_updated
        logger.info("模拟平台 HTTP 拉取完成：%s 条（增量游标=%s，新最大 updated_at=%s）",
                    len(records), updated_since or "（全量）", max_updated or "（无）")
        return records

    @staticmethod
    def _map_record(raw: dict) -> dict:
        """原始记录 → ExternalTask 标准对象 → 引擎记录字典。

        本模拟平台字段名与标准字段一致（自定义模拟约定）；真实平台字段
        映射必须在 real_api_adapter 依据正式文档实现，不得沿用此假设。
        scheduled_at 转本地 naive；created_at/updated_at 原样保留供追溯，
        引擎存储的 external_updated_at 用原始带时区值作增量比较基准。"""
        ext = ExternalTask(
            external_task_id=str(raw.get("external_task_id", "") or ""),
            title=str(raw.get("title", "") or ""),
            wxid=raw.get("wxid"),  # None 保持 NULL 语义（引擎拒绝）
            group_name=str(raw.get("group_name", "") or ""),
            message=str(raw.get("message", "") or ""),
            scheduled_at=to_local_naive(raw.get("scheduled_at")),
            status=str(raw.get("status", "") or "pending"),
            source="api",
            external_created_at=str(raw.get("created_at", "") or ""),
            external_updated_at=str(raw.get("updated_at", "") or ""),
        )
        record = ext.to_record()
        if ext.wxid is None:
            record["wxid"] = None
        return record