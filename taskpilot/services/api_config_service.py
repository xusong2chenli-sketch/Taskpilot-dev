"""外部平台 API 配置服务（0.1.6 TP-016 §3，P0）。

配置存 app_settings 单键 JSON（api_config），一次 UPSERT 原子写入，
沿用 node_config 模式，程序重启后保留。

安全约定（必须遵守）：
- API Key 只以密码形式在界面显示；日志、异常、同步结果摘要、测试报告
  一律使用掩码（mask_api_key），绝不输出原文，绝不提交 Git。
- **存储安全未完成**：当前为本地明文 JSON 存储。Windows 凭据安全存储
  （DPAPI / Credential Manager）仅预留方案，本轮未实现，不得声称已加密保护。
- 无真实 API 文档：test_connection() 永远明确提示"尚未配置真实接口"，
  绝不伪造连接成功；connection_state 只允许 unconfigured / mock_only。
"""
import json
import logging
from urllib.parse import urlparse

from ..migrations import API_CONFIG_KEY, API_CONFIG_DEFAULT
from ..repository import TaskRepository

logger = logging.getLogger(__name__)

# 连接状态约定：无真实接口资料，不存在 connected 态
STATE_UNCONFIGURED = "unconfigured"
STATE_MOCK_ONLY = "mock_only"

# TP-API-001：API 模式（模拟平台 / 真实平台）。真实模式未完成适配前禁止启用。
MODE_MOCK = "mock"
MODE_REAL = "real"
# 配置默认扩展键（并入 api_config JSON，零迁移；旧库缺键按默认兜底）
API_MODE_DEFAULT = MODE_MOCK

def mask_api_key(key) -> str:
    """API Key 掩码：任何日志/展示/报告只允许出现本函数结果。"""
    text = str(key or "")
    if not text:
        return ""
    return "****（已配置，长度 %s）" % len(text)

def validate_base_url(url) -> str:
    """API 地址格式校验：必须 http/https 且含主机名。非法抛 ValueError。"""
    text = str(url or "").strip()
    if not text:
        return ""
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("API 地址格式非法：必须以 http:// 或 https:// 开头且包含主机名")
    return text

class ApiConfigService:
    def __init__(self, repo: TaskRepository):
        self.repo = repo

    def get_config(self) -> dict:
        """读取配置（缺键/坏 JSON 回退默认，不抛异常）。返回含 api_key 原文，
        仅供界面密码框回填；任何展示/日志路径必须先经 mask_api_key。"""
        raw = self.repo.get_setting(API_CONFIG_KEY)
        data = dict(API_CONFIG_DEFAULT)
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    data.update(parsed)
            except (ValueError, TypeError):
                logger.warning("API 配置 JSON 损坏，回退默认配置（不输出原文）")
        # TP-API-001：旧库/旧配置缺新键时兜底（零迁移，不改既有键值）
        data.setdefault("api_mode", API_MODE_DEFAULT)
        data.setdefault("incremental_cursor", None)
        return data

    def _save(self, config: dict) -> None:
        self.repo.set_setting(API_CONFIG_KEY, json.dumps(config, ensure_ascii=False))

    def save_config(self, base_url, api_key) -> dict:
        """保存 API 地址与 Key（地址校验；Key 可空=未配置真实同步）。
        日志只记录掩码，绝不记录 Key 原文。"""
        url = validate_base_url(base_url)
        key = str(api_key or "").strip()
        config = self.get_config()
        config["base_url"] = url
        config["api_key"] = key
        config["connection_state"] = STATE_MOCK_ONLY if (url and key) else STATE_UNCONFIGURED
        self._save(config)
        logger.info("API 配置已保存：地址=%s Key=%s 连接状态=%s",
                    url or "（空）", mask_api_key(key) or "（空）", config["connection_state"])
        return self.get_config()

    def clear_config(self) -> dict:
        """清空地址与 Key（保留自动同步开关与历史同步结果字段）。
        TP-API-001：同时清空增量游标，避免换平台后旧游标误过滤新数据。"""
        config = self.get_config()
        config["base_url"] = ""
        config["api_key"] = ""
        config["connection_state"] = STATE_UNCONFIGURED
        config["incremental_cursor"] = None
        self._save(config)
        logger.info("API 配置已清空（地址、Key 与增量游标移除）")
        return self.get_config()

    # ---- TP-API-001：API 模式与增量游标 ----
    def set_api_mode(self, mode) -> dict:
        """设置 API 模式。真实模式在获得正式 API 文档并完成适配前禁止启用。"""
        mode = str(mode or "").strip().lower()
        if mode == MODE_REAL:
            raise ValueError(
                "真实平台模式尚未完成适配：未获得外部平台正式 API 文档（openapi.json），"
                "禁止启用真实模式。请先使用模拟平台模式。")
        if mode != MODE_MOCK:
            raise ValueError("API 模式非法：仅支持 mock（模拟平台）")
        config = self.get_config()
        config["api_mode"] = MODE_MOCK
        self._save(config)
        logger.info("API 模式已设置：模拟平台（本地 HTTP 模拟服务，非真实业务平台）")
        return self.get_config()

    def set_incremental_cursor(self, cursor) -> None:
        """持久化增量同步游标（外部平台 updated_at 最大值，原始字符串）。"""
        config = self.get_config()
        config["incremental_cursor"] = str(cursor) if cursor else None
        self._save(config)

    def get_incremental_cursor(self):
        return self.get_config().get("incremental_cursor")

    def set_auto_sync_enabled(self, enabled: bool) -> dict:
        config = self.get_config()
        config["auto_sync_enabled"] = bool(enabled)
        self._save(config)
        logger.info("自动同步开关：%s", "启用" if enabled else "暂停")
        return self.get_config()

    def real_sync_ready(self) -> bool:
        """真实 API 同步启用前提：地址与 Key 均已配置。
        注意：即使就绪，本轮也无真实适配器——真实对接须等正式 API 文档。"""
        config = self.get_config()
        return bool(config.get("base_url")) and bool(config.get("api_key"))

    def record_sync_result(self, summary: dict, error=None) -> None:
        """记录最近一次同步时间/结果/错误（摘要不得包含 Key）。

        0.1.7 TP-UI-002-03：持久化完整七项统计（获取/新增/重复跳过/wxid不匹配/
        wxid为空/格式错误/失败）。旧四键 inserted/skipped/failed/simulated 保留，
        兼容 0.1.6 摘要与既有测试；detailed 摘要缺键时按 0 兜底。"""
        config = self.get_config()
        from datetime import datetime
        config["last_sync_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        config["last_sync_result"] = {
            "fetched": summary.get("fetched", 0),
            "inserted": summary.get("inserted", 0),
            "skipped": summary.get("skipped", 0),
            "duplicate_skipped": summary.get("skipped_duplicate", summary.get("duplicate_skipped", 0)),
            "wxid_mismatch": summary.get("skipped_wxid_mismatch", summary.get("wxid_mismatch", 0)),
            "wxid_empty": summary.get("skipped_wxid_empty", summary.get("wxid_empty", 0)),
            "format_error": summary.get("skipped_format", summary.get("format_error", 0)),
            "failed": summary.get("failed", 0),
            "updated": summary.get("updated", 0),
            "simulated": summary.get("simulated", True),
        }
        config["last_sync_error"] = str(error) if error else None
        self._save(config)

    def test_connection(self) -> dict:
        """测试连接：当前没有真实 API 资料，必须明确提示尚未配置真实接口，
        不得伪造连接成功。返回 {"ok": False, "message": ...}。"""
        config = self.get_config()
        if not config.get("base_url") or not config.get("api_key"):
            message = ("尚未配置真实接口：请先填写 API 地址与 API Key。"
                       "当前版本未获得外部平台正式 API 文档，无法进行真实连接测试；"
                       "开发测试请使用模拟数据源（MockTaskAdapter）。")
        else:
            message = ("尚未配置真实接口：已保存地址与 Key（Key=%s），但当前版本未获得"
                       "外部平台正式 API 文档（请求方式/鉴权/响应结构未定），"
                       "不会发起真实请求，也不伪造连接成功。模拟同步可正常使用。"
                       % mask_api_key(config.get("api_key")))
        logger.info("API 连接测试：%s", message)
        return {"ok": False, "message": message}

    def test_mock_connection(self) -> dict:
        """TP-API-001：测试与本地模拟平台的连接（真实 HTTP GET /health）。

        仅验证模拟服务可达，绝不声称真实平台连接成功；文案不含"连接成功"。
        日志只输出掩码，不输出 Key 原文。延迟导入适配器避免循环依赖。"""
        config = self.get_config()
        base_url = str(config.get("base_url") or "").strip()
        api_key = str(config.get("api_key") or "").strip()
        if not base_url or not api_key:
            message = ("模拟平台未配置：请先填写模拟 API 地址与 API Key"
                       "（可先独立启动模拟平台服务获取）。")
            logger.info("模拟平台连接测试：%s", message)
            return {"ok": False, "message": message, "simulated": True}
        from ..adapters.mock_api_adapter import HttpMockApiAdapter
        try:
            adapter = HttpMockApiAdapter(base_url, api_key, timeout=5)
            result = adapter.health_check()
        except Exception as e:
            # 异常消息可能含 URL，不含 Key；仍统一走安全文案
            logger.error("模拟平台连接测试异常：%s", e)
            result = {"ok": False,
                      "message": "模拟平台连接失败：%s（请确认模拟服务已启动、地址与 Key 正确）" % e,
                      "simulated": True}
        logger.info("模拟平台连接测试：ok=%s Key=%s", result.get("ok"), mask_api_key(api_key))
        return result