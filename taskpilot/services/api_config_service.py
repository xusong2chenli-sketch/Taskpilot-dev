"""外部平台 API 配置服务（0.1.6 TP-016 §3；TP-API-001-R1 真实只读模式）。

配置存 app_settings 单键 JSON（api_config），一次 UPSERT 原子写入，
沿用 node_config 模式，程序重启后保留。

安全约定（必须遵守）：
- API Key 只以密码形式在界面显示；日志、异常、同步结果摘要、测试报告
  一律使用掩码（mask_api_key），绝不输出原文，绝不提交 Git。
- TP-API-001-R2：Key 落盘必须 Windows DPAPI 加密（security_store，当前
  用户范围），fail closed——DPAPI 不可用/失败时抛 SecretStoreError 整体
  拒绝保存，**不再明文回退**；不得把 UI 掩码说成加密。旧明文配置兼容
  读取（unprotect_secret 对未加密值原样返回），下次保存时升级为加密。
- test_connection() 为旧版语义（兼容既有调用/测试），永远明确提示
  "尚未配置真实接口"，不伪造成功；真实只读探测走 test_real_connection()
  （仅 GET /wxb-task/list?limit=1，绝不写入）。
- connection_state：unconfigured / mock_only / real_configured（已配置
  未探测）/ connected_verified（仅真实只读探测成功后设置）。
"""
import json
import logging
from urllib.parse import urlparse

from ..migrations import API_CONFIG_KEY, API_CONFIG_DEFAULT
from ..repository import TaskRepository
from .security_store import protect_secret, unprotect_secret

logger = logging.getLogger(__name__)

# 连接状态约定：connected_verified 只能由真实只读探测成功设置
STATE_UNCONFIGURED = "unconfigured"
STATE_MOCK_ONLY = "mock_only"
STATE_REAL_CONFIGURED = "real_configured"
STATE_CONNECTED_VERIFIED = "connected_verified"

# TP-API-001 / R1：API 模式（模拟平台 / 真实平台只读）。
MODE_MOCK = "mock"
MODE_REAL = "real"
# 配置默认扩展键（并入 api_config JSON，零迁移；旧库缺键按默认兜底）
API_MODE_DEFAULT = MODE_MOCK
# TP-API-001-R1：真实平台 OpenAPI 根地址（任务书给定）
REAL_DEFAULT_BASE_URL = "https://www.hnwb.net/openapi"

# TP-API-001-R2（用户要求 1/2）：双平台独立配置。
# hnwb 沿用旧键 api_config（既有配置/测试零迁移兼容）；
# sxjob 独立新键 api_config_sxjob（地址/Key/模式/连接状态/同步结果互不影响）。
PLATFORM_HNWB = "hnwb"
PLATFORM_SXJOB = "sxjob"
SUPPORTED_PLATFORMS = (PLATFORM_HNWB, PLATFORM_SXJOB)
PLATFORM_CONFIG_KEYS = {PLATFORM_HNWB: API_CONFIG_KEY,
                        PLATFORM_SXJOB: "api_config_sxjob"}
PLATFORM_DEFAULT_BASE_URLS = {PLATFORM_HNWB: REAL_DEFAULT_BASE_URL,
                              PLATFORM_SXJOB: "https://www.sxjob.net/openapi"}
PLATFORM_LABELS = {PLATFORM_HNWB: "hnwb.net（任务平台）",
                   PLATFORM_SXJOB: "sxjob.net（职位平台）"}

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
    def __init__(self, repo: TaskRepository, platform: str = PLATFORM_HNWB):
        """TP-API-001-R2：每平台一个服务实例（独立存储键/连接状态/同步结果）。
        缺省 platform=hnwb 保持全部既有调用与测试语义零变化。"""
        self.repo = repo
        self.platform = str(platform or PLATFORM_HNWB).strip().lower()
        if self.platform not in SUPPORTED_PLATFORMS:
            raise ValueError(f"未知平台：{platform}（支持 {SUPPORTED_PLATFORMS}）")
        self.config_key = PLATFORM_CONFIG_KEYS[self.platform]
        self.default_base_url = PLATFORM_DEFAULT_BASE_URLS[self.platform]

    def get_config(self) -> dict:
        """读取配置（缺键/坏 JSON 回退默认，不抛异常）。返回含 api_key 原文，
        仅供界面密码框回填与适配器构造；任何展示/日志路径必须先经 mask_api_key。

        TP-API-001-R1：存储中的 api_key 若为 DPAPI 密文（key_encrypted=True）
        在此解密回填；解密失败（换用户/换机/损坏）返回空 Key 并置
        key_decrypt_failed=True，由界面提示重新填写，绝不返回密文冒充 Key。"""
        raw = self.repo.get_setting(self.config_key)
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
        # TP-API-001-R2：sxjob 无模拟服务，地址缺省给任务书给定的 OpenAPI 根
        # （仅展示兜底，未保存 Key 前不会发起任何请求）；hnwb 行为零变化。
        if self.platform == PLATFORM_SXJOB and not data.get("base_url"):
            data["base_url"] = self.default_base_url
        # TP-API-001-R1：密钥加密标志与解密回填（旧明文配置 encrypted=False 原样兼容）
        data.setdefault("key_encrypted", False)
        data.setdefault("key_decrypt_failed", False)
        stored_key = str(data.get("api_key") or "")
        if stored_key:
            plain, ok = unprotect_secret(stored_key, bool(data.get("key_encrypted")))
            if ok:
                data["api_key"] = plain
            else:
                data["api_key"] = ""
                data["key_decrypt_failed"] = True
        return data

    def _save(self, config: dict) -> None:
        """原子写回。TP-API-001-R1：get_config 返回的 api_key 是解密后明文，
        任何写回路径都必须先经 _storage_view 重新加密，绝不把明文落盘。
        TP-API-001-R2：DPAPI 失败 fail closed——_storage_view 抛
        SecretStoreError，本次保存整体拒绝（不产生半写状态）。"""
        self.repo.set_setting(self.config_key,
                              json.dumps(self._storage_view(config), ensure_ascii=False))

    @staticmethod
    def _storage_view(config: dict) -> dict:
        """内存配置（api_key 明文）→ 落盘视图（DPAPI 密文 + key_encrypted）。
        R2 fail closed：DPAPI 不可用/失败时抛 SecretStoreError，
        **绝不回退明文**（R1 明文降级已废止，见 docs 豁免记录）。"""
        stored = dict(config)
        stored.pop("key_decrypt_failed", None)  # 运行时状态不落盘
        key = str(stored.get("api_key") or "")
        if key:
            cipher, encrypted = protect_secret(key)  # 失败抛 SecretStoreError
            stored["api_key"] = cipher
            stored["key_encrypted"] = encrypted
        else:
            stored["api_key"] = ""
            stored["key_encrypted"] = False
        return stored

    def save_config(self, base_url, api_key) -> dict:
        """保存 API 地址与 Key（地址校验；Key 可空=未配置同步）。
        TP-API-001-R2：Key 必须 DPAPI 加密落盘（fail closed）——加密不可用/
        失败抛 SecretStoreError 整体拒绝保存，不再明文回退。日志只记录掩码。"""
        url = validate_base_url(base_url)
        key = str(api_key or "").strip()
        config = self.get_config()
        config["base_url"] = url
        config["api_key"] = key
        # sxjob 专项（H-015 取证根因）：用户常把成功客户端展示的完整接口地址
        # （…/openapi/job/list）填进"API 服务地址"，适配器按根地址语义再拼
        # /job/list → 重复路径 → 平台回 422/90006 被误报为 Key 无权限。
        # 适配层已做防呆（见 sxjob_api_adapter._normalize_base_url，等价于
        # 成功客户端直接请求 src.url 的效果），此处如实记录一次纠正日志，
        # 不阻断保存、不改写用户输入（地址原样保留）。
        if (self.platform == PLATFORM_SXJOB and url
                and urlparse(url).path.rstrip("/").endswith("/job/list")):
            logger.warning("sxjob API 服务地址填的是完整接口路径（%s）：适配器已自动按"
                           " OpenAPI 根地址处理（等价直接请求该接口）；建议改为填写 "
                           "%s（不含 /job/list 后缀）", url, self.default_base_url)
        if url and key:
            # sxjob 无模拟服务：配置齐备即真实只读（未探测）
            config["connection_state"] = (STATE_REAL_CONFIGURED
                                          if (config.get("api_mode") == MODE_REAL
                                              or self.platform == PLATFORM_SXJOB)
                                          else STATE_MOCK_ONLY)
        else:
            config["connection_state"] = STATE_UNCONFIGURED
        self._save(config)
        saved = self.get_config()
        logger.info("API 配置已保存：地址=%s Key=%s 加密=%s 连接状态=%s",
                    url or "（空）", mask_api_key(key) or "（空）",
                    "DPAPI" if saved.get("key_encrypted") else "明文（风险已标注）",
                    config["connection_state"])
        return saved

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

    # ---- TP-API-001 / R1：API 模式与增量游标 ----
    def set_api_mode(self, mode) -> dict:
        """设置 API 模式（TP-API-001-R1 放开真实只读模式）。

        - real：必须已保存地址与 Key，否则拒绝（不带着空配置进入真实模式）；
          切换后连接状态重置为 real_configured（未探测），只有
          test_real_connection 真实只读探测成功才升级 connected_verified。
        - mock：回到模拟平台；已有配置保持 mock_only。
        - 其他值：拒绝。真实模式本阶段只读，真实企微发送仍禁用。"""
        mode = str(mode or "").strip().lower()
        if mode not in (MODE_MOCK, MODE_REAL):
            raise ValueError("API 模式非法：仅支持 mock（模拟平台）/ real（真实平台只读）")
        config = self.get_config()
        if mode == MODE_REAL:
            if not config.get("base_url") or not config.get("api_key"):
                raise ValueError(
                    "启用真实平台模式前必须先保存 API 地址与 API Key"
                    "（真实平台本阶段仅只读；Key 不会写入日志）。")
            config["api_mode"] = MODE_REAL
            config["connection_state"] = STATE_REAL_CONFIGURED
            config["incremental_cursor"] = None  # 真实增量规则未验证：换模式清游标
            self._save(config)
            logger.info("API 模式已设置：真实平台只读（hnwb.net OpenAPI，仅 GET，真实发送仍禁用）")
        else:
            config["api_mode"] = MODE_MOCK
            if config.get("base_url") and config.get("api_key"):
                config["connection_state"] = STATE_MOCK_ONLY
            else:
                config["connection_state"] = STATE_UNCONFIGURED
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
        TP-API-001-R1：真实只读适配器已实现；是否已验证连接以
        connection_state=connected_verified 为准（仅探测成功设置）。"""
        config = self.get_config()
        return bool(config.get("base_url")) and bool(config.get("api_key"))

    def record_sync_result(self, summary: dict, error=None) -> None:
        """记录最近一次同步时间/结果/错误（摘要不得包含 Key）。

        0.1.7 TP-UI-002-03：持久化完整七项统计（获取/新增/重复跳过/wxid不匹配/
        wxid为空/格式错误/失败）。旧四键 inserted/skipped/failed/simulated 保留，
        兼容 0.1.6 摘要与既有测试；detailed 摘要缺键时按 0 兜底。"""
        config = self.get_config()
        from ..time_utils import business_now_str
        config["last_sync_at"] = business_now_str()  # R3 §3：固定业务时区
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
            # TP-API-001-R2 新增统计（缺省 0，旧摘要/旧测试零变化）
            "inserted_paused": summary.get("inserted_paused", 0),
            "skipped_detail_error": summary.get("skipped_detail_error", 0),
            "skipped_unsupported_type": summary.get("skipped_unsupported_type", 0),
        }
        # R3 §2：错误文本可能回显服务端报文/键值，落库前统一脱敏
        from ..security_utils import sanitize_text
        config["last_sync_error"] = sanitize_text(error) if error else None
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

    def test_real_connection(self) -> dict:
        """TP-API-001-R1：真实平台只读连接探测（GET /wxb-task/list?limit=1）。

        - 未配置地址/Key → 明确提示，不发请求；
        - 探测成功 → connection_state 升级 connected_verified（唯一入口）；
        - 失败 → 保持 real_configured/unconfigured，绝不伪造成功；
        - 全程只读；日志只输出掩码。"""
        config = self.get_config()
        base_url = str(config.get("base_url") or "").strip()
        api_key = str(config.get("api_key") or "").strip()
        if not base_url or not api_key:
            message = ("真实平台未配置：请先填写 API 地址与 API Key"
                       "（%s OpenAPI 根地址 %s）。"
                       % (PLATFORM_LABELS[self.platform], self.default_base_url))
            logger.info("真实平台连接测试：%s", message)
            return {"ok": False, "message": message, "simulated": False,
                    "platform": self.platform}
        # R2：按平台选择只读客户端（sxjob 仅职位列表探测；hnwb 任务列表探测）
        if self.platform == PLATFORM_SXJOB:
            from ..adapters.sxjob_api_adapter import SxjobReadonlyClient
            client_cls = SxjobReadonlyClient
        else:
            from ..adapters.real_api_adapter import HnwbReadonlyClient
            client_cls = HnwbReadonlyClient
        try:
            client = client_cls(base_url, api_key, timeout=5)
            result = client.health_check()
        except Exception as e:
            logger.error("真实平台连接测试异常：%s", e)
            result = {"ok": False, "simulated": False,
                      "message": "真实平台连接测试失败：%s（请确认地址可达、API Key 正确）" % e}
        result["platform"] = self.platform
        if result.get("ok"):
            config["connection_state"] = STATE_CONNECTED_VERIFIED
            self._save(config)
        logger.info("真实平台连接测试（%s）：ok=%s Key=%s",
                    self.platform, result.get("ok"), mask_api_key(api_key))
        return result