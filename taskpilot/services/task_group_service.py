"""API 任务群配置服务（0.1.6 TP-016 §5，P0）。

参考 AutoGo"API 任务群"：配置默认 API 任务群名称，支持修改/启用/停用。
配置存 app_settings 单键 JSON（api_task_group_config），原子写入，重启保留。

核心边界（必须遵守）：
- 外部平台原始群名称 ≠ 实际企业微信群名称。导入时原始群名原样保留在
  tasks.group_name 与 task_external_meta.group_name；没有明确映射规则时，
  绝不自动把两者当作同一个名称。
- 映射结构（mappings: 外部群名→实际企微群名）本轮仅预留，mapping_ready
  默认 False；resolve_group 在映射缺失时返回 None + unmapped，安全不猜测。
- 任务执行前仍必须通过本机节点 wxid 精确匹配（群配置不改变该规则）。
"""
import json
import logging

from ..migrations import API_TASK_GROUP_CONFIG_KEY, API_TASK_GROUP_CONFIG_DEFAULT
from ..repository import TaskRepository

logger = logging.getLogger(__name__)

RESOLVE_MAPPED = "mapped"
RESOLVE_UNMAPPED = "unmapped"
RESOLVE_DISABLED = "disabled"

class TaskGroupService:
    def __init__(self, repo: TaskRepository):
        self.repo = repo

    def get_config(self) -> dict:
        raw = self.repo.get_setting(API_TASK_GROUP_CONFIG_KEY)
        data = dict(API_TASK_GROUP_CONFIG_DEFAULT)
        data["mappings"] = {}
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    data.update(parsed)
                    if not isinstance(data.get("mappings"), dict):
                        data["mappings"] = {}
            except (ValueError, TypeError):
                logger.warning("API 任务群配置 JSON 损坏，回退默认配置")
        return data

    def _save(self, config: dict) -> None:
        self.repo.set_setting(API_TASK_GROUP_CONFIG_KEY, json.dumps(config, ensure_ascii=False))

    def set_group_name(self, name) -> dict:
        """设置/修改默认 API 任务群名称（空串=清除默认群名）。
        TP-UI-001：保存时记录修改时间（JSON 内字段，不改表结构）。"""
        from datetime import datetime
        config = self.get_config()
        config["default_group_name"] = str(name or "").strip()
        config["updated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        self._save(config)
        logger.info("API 任务群默认群名已设置：%s", config["default_group_name"] or "（空）")
        return self.get_config()

    def set_enabled(self, enabled: bool) -> dict:
        from datetime import datetime
        config = self.get_config()
        config["enabled"] = bool(enabled)
        config["updated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        self._save(config)
        logger.info("API 任务群配置：%s", "启用" if enabled else "停用")
        return self.get_config()

    def resolve_group(self, external_group_name) -> tuple:
        """外部群名 → 实际企微群名映射（本轮仅预留结构，无映射规则）。

        返回 (mapped_name 或 None, status)：
        - 配置停用 → (None, "disabled")
        - mappings 无该外部群名的明确规则 → (None, "unmapped")，绝不自动等同
        - 有明确规则 → (规则值, "mapped")
        导入方必须保留原始群名，映射结果仅作展示/后续阶段使用。"""
        config = self.get_config()
        if not config.get("enabled"):
            return None, RESOLVE_DISABLED
        name = str(external_group_name or "").strip()
        mappings = config.get("mappings") or {}
        if name and name in mappings and mappings[name]:
            return str(mappings[name]), RESOLVE_MAPPED
        return None, RESOLVE_UNMAPPED