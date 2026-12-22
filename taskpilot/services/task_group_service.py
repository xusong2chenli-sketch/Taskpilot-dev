"""API 任务群配置服务（0.1.6 TP-016 §5，P0；0.1.7 TP-UI-002-04 扩展）。

参考 AutoGo"API 任务群"：配置默认 API 任务群名称，支持修改/启用/停用。
配置存 app_settings 单键 JSON（api_task_group_config），原子写入，重启保留。

0.1.7 增量（TP-UI-002-04）：
- 映射条目新增/修改/删除（add_mapping/update_mapping/remove_mapping），
  供群配置管理页真实调用；删除操作的二次确认由界面层负责。
- 配置变更写入操作记录 operation_log（JSON 内数组，上限 200 条截断最旧），
  零数据库迁移，旧配置缺该键时安全兜底为空列表。

核心边界（必须遵守）：
- 外部平台原始群名称 ≠ 实际企业微信群名称。导入时原始群名原样保留在
  tasks.group_name 与 task_external_meta.group_name；没有明确映射规则时，
  绝不自动把两者当作同一个名称。
- 映射结构（mappings: 外部群名→实际企微群名）；resolve_group 在映射缺失时
  返回 None + unmapped，安全不猜测。mapping_ready 默认 False 保留兼容。
- 任务执行前仍必须通过本机节点 wxid 精确匹配（群配置不改变该规则）。
"""
import json
import logging
from datetime import datetime

from ..migrations import API_TASK_GROUP_CONFIG_KEY, API_TASK_GROUP_CONFIG_DEFAULT
from ..repository import TaskRepository

logger = logging.getLogger(__name__)

RESOLVE_MAPPED = "mapped"
RESOLVE_UNMAPPED = "unmapped"
RESOLVE_DISABLED = "disabled"

OPERATION_LOG_LIMIT = 200  # 操作记录上限：超出截断最旧条目，防止配置 JSON 无限膨胀


def _now() -> str:
    # R3 §3：业务时间戳固定 Asia/Shanghai，不依赖系统时区
    from ..time_utils import business_now_str
    return business_now_str()

class TaskGroupService:
    def __init__(self, repo: TaskRepository):
        self.repo = repo

    def get_config(self) -> dict:
        raw = self.repo.get_setting(API_TASK_GROUP_CONFIG_KEY)
        data = dict(API_TASK_GROUP_CONFIG_DEFAULT)
        data["mappings"] = {}
        data["operation_log"] = []  # TP-UI-002：旧配置无此键时安全兜底
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    data.update(parsed)
                    if not isinstance(data.get("mappings"), dict):
                        data["mappings"] = {}
                    if not isinstance(data.get("operation_log"), list):
                        data["operation_log"] = []
            except (ValueError, TypeError):
                logger.warning("API 任务群配置 JSON 损坏，回退默认配置")
        return data

    def _save(self, config: dict) -> None:
        self.repo.set_setting(API_TASK_GROUP_CONFIG_KEY, json.dumps(config, ensure_ascii=False))

    def _append_log(self, config: dict, operation: str, target: str,
                    from_value, to_value) -> None:
        """配置变更操作记录（TP-UI-002-04）：时间/操作/对象/变更前/变更后。
        存配置 JSON 内，零迁移；超过上限截断最旧条目。"""
        log = config.get("operation_log")
        if not isinstance(log, list):
            log = []
        log.append({"time": _now(), "operation": operation, "target": target,
                    "from_value": from_value, "to_value": to_value})
        config["operation_log"] = log[-OPERATION_LOG_LIMIT:]

    def operation_log(self) -> list:
        """读取配置变更操作记录（按写入顺序，最旧在前；展示层自行倒序）。"""
        log = self.get_config().get("operation_log") or []
        return log if isinstance(log, list) else []

    def set_group_name(self, name) -> dict:
        """设置/修改默认 API 任务群名称（空串=清除默认群名）。
        TP-UI-001：保存时记录修改时间（JSON 内字段，不改表结构）。
        TP-UI-002：变更写入操作记录。"""
        config = self.get_config()
        old = config.get("default_group_name") or ""
        new = str(name or "").strip()
        config["default_group_name"] = new
        config["updated_at"] = _now()
        self._append_log(config, "修改默认群名", "default_group_name", old, new)
        self._save(config)
        logger.info("API 任务群默认群名已设置：%s", new or "（空）")
        return self.get_config()

    def set_enabled(self, enabled: bool) -> dict:
        config = self.get_config()
        old = bool(config.get("enabled"))
        new = bool(enabled)
        config["enabled"] = new
        config["updated_at"] = _now()
        self._append_log(config, "启用配置" if new else "停用配置", "enabled",
                         "启用" if old else "停用", "启用" if new else "停用")
        self._save(config)
        logger.info("API 任务群配置：%s", "启用" if new else "停用")
        return self.get_config()

    def add_mapping(self, external_group_name, actual_group_name) -> dict:
        """新增群映射条目（TP-UI-002-04）。
        外部群名与实际企微群名均必填；外部群名重复时拒绝（修改请用 update_mapping）。"""
        external = str(external_group_name or "").strip()
        actual = str(actual_group_name or "").strip()
        if not external:
            raise ValueError("外部平台群名称不能为空")
        if not actual:
            raise ValueError("实际企业微信群名称不能为空")
        config = self.get_config()
        mappings = config.get("mappings") or {}
        if external in mappings:
            raise ValueError(f"外部群名已存在映射：{external}（请使用修改而非新增）")
        mappings[external] = actual
        config["mappings"] = mappings
        config["updated_at"] = _now()
        self._append_log(config, "新增映射", external, "", actual)
        self._save(config)
        logger.info("群映射已新增：%s → %s", external, actual)
        return self.get_config()

    def update_mapping(self, external_group_name, new_actual_group_name) -> dict:
        """修改外部群名对应的实际企微群名（TP-UI-002-04）。条目不存在时拒绝。"""
        external = str(external_group_name or "").strip()
        actual = str(new_actual_group_name or "").strip()
        if not external:
            raise ValueError("外部平台群名称不能为空")
        if not actual:
            raise ValueError("实际企业微信群名称不能为空")
        config = self.get_config()
        mappings = config.get("mappings") or {}
        if external not in mappings:
            raise ValueError(f"外部群名不存在映射：{external}（请先新增）")
        old = mappings[external]
        mappings[external] = actual
        config["mappings"] = mappings
        config["updated_at"] = _now()
        self._append_log(config, "修改映射", external, old, actual)
        self._save(config)
        logger.info("群映射已修改：%s → %s", external, actual)
        return self.get_config()

    def remove_mapping(self, external_group_name) -> dict:
        """删除群映射条目（TP-UI-002-04；界面删除前必须二次确认）。不存在时拒绝。
        删除后 resolve_group 对该外部群名返回 unmapped，绝不自动等同实际群名。"""
        external = str(external_group_name or "").strip()
        if not external:
            raise ValueError("外部平台群名称不能为空")
        config = self.get_config()
        mappings = config.get("mappings") or {}
        if external not in mappings:
            raise ValueError(f"外部群名不存在映射：{external}")
        old = mappings.pop(external)
        config["mappings"] = mappings
        config["updated_at"] = _now()
        self._append_log(config, "删除映射", external, old, "")
        self._save(config)
        logger.info("群映射已删除：%s（原映射：%s）", external, old)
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