"""外部群映射服务（TP-API-001-R1，0.1.8-R1）。

职责（任务书 §二.3 / §六）：
- 缓存真实平台外部群列表（GET /qwb/group-list）与群标签
  （GET /qwb/group-label/list）到 app_settings 单键 JSON（零迁移）；
- 维护「外部群标识（chat_id / to_wxids 中的群标识）→ 本机企微实际群名称」
  的**明确映射**；
- 解析时绝不自动等同：外部 chat_id 与本机企微群标识不是同一体系，
  没有明确映射一律返回 None + unmapped（与 TaskGroupService 同一保守语义）。

与 TaskGroupService 的分工：
- TaskGroupService：外部平台**群名称** → 实际企微群名（既有功能，不动）；
- GroupMappingService：外部平台**群标识 chat_id**（to_wxids）→ 实际企微群名
  （R1 新增），并提供外部群列表/标签缓存供界面展示。
两者互不覆盖；任务执行前仍必须通过本机节点 wxid 精确匹配。

安全：缓存与映射均不含 API Key；日志不输出凭据。
"""
import json
import logging
from datetime import datetime

from ..repository import TaskRepository

logger = logging.getLogger(__name__)

GROUP_MAPPING_KEY = "external_group_mapping"
OPERATION_LOG_LIMIT = 200

RESOLVE_MAPPED = "mapped"
RESOLVE_UNMAPPED = "unmapped"


def _now() -> str:
    # R3 §3：业务时间戳固定 Asia/Shanghai，不依赖系统时区
    from ..time_utils import business_now_str
    return business_now_str()


def _normalize_group(raw: dict) -> dict:
    """外部群原始记录 → 展示用标准字段（OpenAPI 给定字段名；未命中留空）。

    R3 §2：群主 owner/owner_name 属个人敏感字段，**不再落缓存**——
    仅保留映射与展示业务必需的 id/chat_id/name/total/labels（白名单）。"""
    labels = raw.get("labelList")
    label_texts = []
    if isinstance(labels, list):
        for one in labels:
            if isinstance(one, dict):
                label_texts.append(str(one.get("name") or one.get("label_name") or ""))
            elif one is not None:
                label_texts.append(str(one))
    return {"id": str(raw.get("id", "") or ""),
            "chat_id": str(raw.get("chat_id", "") or ""),
            "name": str(raw.get("name", "") or ""),
            "total": raw.get("total"),
            "labels": [t for t in label_texts if t]}


class GroupMappingService:
    def __init__(self, repo: TaskRepository, platform: str = "hnwb"):
        """TP-API-001-R2：外部群映射按平台命名空间隔离（用户要求 7——
        两个平台的外部群标识分别建立映射，不能混用）。
        hnwb 沿用旧键 external_group_mapping（既有映射零迁移兼容）；
        其他平台用 external_group_mapping_<platform>。"""
        self.repo = repo
        self.platform = str(platform or "hnwb").strip().lower() or "hnwb"
        self.storage_key = (GROUP_MAPPING_KEY if self.platform == "hnwb"
                            else f"{GROUP_MAPPING_KEY}_{self.platform}")

    # ---- 存储（单键 JSON，零迁移） ----
    def get_config(self) -> dict:
        raw = self.repo.get_setting(self.storage_key)
        data = {"groups": [], "labels": [], "cached_at": None,
                "mappings": {}, "operation_log": []}
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    for key in data:
                        if key in parsed:
                            data[key] = parsed[key]
            except (ValueError, TypeError):
                logger.warning("外部群映射配置 JSON 损坏，回退默认（不输出原文）")
        if not isinstance(data["groups"], list):
            data["groups"] = []
        # R3 §2：历史缓存兼容清洗——R2 及以前缓存可能含 owner/owner_name
        # 个人字段，读出时按白名单剔除（下次 _save 落盘即为清洗后数据）
        from ..security_utils import sanitize_payload
        data["groups"] = [
            sanitize_payload(g, keep_keys=("id", "chat_id", "name", "total", "labels"))
            if isinstance(g, dict) else g
            for g in data["groups"]]
        if not isinstance(data["labels"], list):
            data["labels"] = []
        if not isinstance(data["mappings"], dict):
            data["mappings"] = {}
        if not isinstance(data["operation_log"], list):
            data["operation_log"] = []
        return data

    def _save(self, config: dict) -> None:
        self.repo.set_setting(self.storage_key, json.dumps(config, ensure_ascii=False))

    def _append_log(self, config: dict, operation: str, target: str,
                    from_value, to_value) -> None:
        log = config.get("operation_log") or []
        log.append({"time": _now(), "operation": operation, "target": target,
                    "from_value": from_value, "to_value": to_value})
        config["operation_log"] = log[-OPERATION_LOG_LIMIT:]

    # ---- 外部群列表/标签缓存（只读拉取后调用） ----
    def cache_groups(self, payload: dict) -> dict:
        """缓存 GET /qwb/group-list 响应（原始列表经 extract_list_payload 提取）。
        返回 {"ok", "count", "cached_at", "errors"}；结构不符明确报错不猜测。"""
        from ..adapters.real_api_adapter import extract_list_payload
        from .sync_service import SyncError
        try:
            items = extract_list_payload(payload, "data", "list", "rows", "groups", "items")
        except SyncError as e:
            return {"ok": False, "count": 0, "cached_at": None, "errors": [str(e)]}
        groups = [_normalize_group(one) for one in items if isinstance(one, dict)]
        config = self.get_config()
        config["groups"] = groups
        config["cached_at"] = _now()
        self._save(config)
        logger.info("外部群列表已缓存：%s 个（只读拉取）", len(groups))
        return {"ok": True, "count": len(groups), "cached_at": config["cached_at"], "errors": []}

    def cache_labels(self, payload: dict) -> dict:
        """缓存 GET /qwb/group-label/list 响应（标签 ID 与名称）。"""
        from ..adapters.real_api_adapter import extract_list_payload
        from .sync_service import SyncError
        try:
            items = extract_list_payload(payload, "data", "list", "rows", "labels", "items")
        except SyncError as e:
            return {"ok": False, "count": 0, "errors": [str(e)]}
        labels = []
        for one in items:
            if isinstance(one, dict):
                labels.append({"id": str(one.get("id", "") or ""),
                               "name": str(one.get("name") or one.get("label_name") or "")})
        config = self.get_config()
        config["labels"] = labels
        config["labels_cached_at"] = _now()
        self._save(config)
        logger.info("外部群标签已缓存：%s 个（只读拉取）", len(labels))
        return {"ok": True, "count": len(labels), "errors": []}

    def cached_groups(self) -> list:
        return self.get_config()["groups"]

    def cached_labels(self) -> list:
        return self.get_config()["labels"]

    # ---- 明确映射：外部群标识 chat_id → 本机企微实际群名 ----
    def set_mapping(self, chat_id, actual_group_name) -> dict:
        """新增/覆盖一条明确映射（两侧必填；覆盖前记录旧值）。
        绝不自动从群列表生成映射——必须人工确认。"""
        cid = str(chat_id or "").strip()
        actual = str(actual_group_name or "").strip()
        if not cid:
            raise ValueError("外部群标识（chat_id）不能为空")
        if not actual:
            raise ValueError("本机企微实际群名称不能为空")
        config = self.get_config()
        mappings = config["mappings"]
        old = mappings.get(cid, "")
        mappings[cid] = actual
        self._append_log(config, "修改映射" if old else "新增映射", cid, old, actual)
        self._save(config)
        logger.info("外部群标识映射已保存：%s → %s", cid, actual)
        return self.get_config()

    def remove_mapping(self, chat_id) -> dict:
        cid = str(chat_id or "").strip()
        if not cid:
            raise ValueError("外部群标识（chat_id）不能为空")
        config = self.get_config()
        if cid not in config["mappings"]:
            raise ValueError(f"外部群标识不存在映射：{cid}")
        old = config["mappings"].pop(cid)
        self._append_log(config, "删除映射", cid, old, "")
        self._save(config)
        logger.info("外部群标识映射已删除：%s（原映射：%s）", cid, old)
        return self.get_config()

    def resolve_chat_id(self, chat_id) -> tuple:
        """外部群标识 → (本机企微群名或 None, 状态)。
        无明确映射 → (None, unmapped)：绝不把外部 chat_id 自动当作本机群标识。"""
        cid = str(chat_id or "").strip()
        mappings = self.get_config()["mappings"]
        if cid and cid in mappings and mappings[cid]:
            return str(mappings[cid]), RESOLVE_MAPPED
        return None, RESOLVE_UNMAPPED

    def operation_log(self) -> list:
        return self.get_config()["operation_log"]