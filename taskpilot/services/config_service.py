"""统一配置管理服务（TP-SET-001）。

设计原则：**不建立平行配置体系**。本模块只是各既有服务（节点、平台 API、
同步/重试、授权门控、日志级别）之上的统一读写门面 + 类型/范围校验 + 敏感字段
掩码 + 变更审计。所有落盘仍走各自既有键（node_config / api_config /
api_config_sxjob / sync_interval_seconds / max_retries / enforce_license_gate /
log_level），复用既有读写路径，保证 UI 各页与调度、发送、授权行为零改变。

安全约定：
- 敏感字段（API Key）永不返回明文，只返回掩码；写入前经各服务自身的 DPAPI 加密。
- 每次配置写入都记一条 config_change_logs 审计（键/分类/变更前后掩码值/结果/时间），
  审计表只追加不删除；审计值本身已掩码，绝不含凭据原文。
- 配置项有类型/范围校验，非法输入拒绝（记录 result=rejected 审计），不得写入。
- "危险操作前置校验"：提供 validate_runtime()，供上层在启动真实发送/同步前判断
  配置是否合法；配置非法时返回不可启动原因，禁止放行危险操作。
"""
import logging

from ..repository import TaskRepository
from ..time_utils import business_now_str
from .api_config_service import (PLATFORM_HNWB, PLATFORM_SXJOB, SUPPORTED_PLATFORMS,
                                 mask_api_key, validate_base_url)
from .node_service import normalize_wxid

logger = logging.getLogger(__name__)

# 日志级别枚举（与 logutil 级别一致）
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
LOG_LEVEL_KEY = "log_level"
DEFAULT_LOG_LEVEL = "INFO"

# 审计结果
AUDIT_SUCCESS = "success"
AUDIT_REJECTED = "rejected"

# 敏感键（审计/展示一律掩码，不记录原文）
SENSITIVE_SUFFIX = ("api_key",)


def _is_sensitive(key: str) -> bool:
    k = (key or "").lower()
    return any(s in k for s in SENSITIVE_SUFFIX) or "key" in k or "secret" in k or "token" in k


def _mask_for_audit(key: str, value, force: bool = False) -> str:
    """审计/展示用的值快照：敏感字段掩码，长值截断，绝不落原文。"""
    text = "" if value is None else str(value)
    if force or _is_sensitive(key):
        return mask_api_key(text) if text else "(空)"
    if len(text) > 120:
        return text[:120] + "…(已截断)"
    return text


class ConfigService:
    """统一配置门面：集中校验、掩码、审计，实际存储委派各既有服务。"""

    def __init__(self, repo: TaskRepository, settings=None, node=None,
                 api_configs=None):
        self.repo = repo
        self._settings = settings
        self._node = node
        self._api_configs = api_configs or {}

    # ---- 依赖懒加载（避免与 main_window 装配强耦合，测试可直接注入） ----
    @property
    def settings(self):
        if self._settings is None:
            from .settings_service import SettingsService
            self._settings = SettingsService(self.repo)
        return self._settings

    @property
    def node(self):
        if self._node is None:
            from .node_service import NodeService
            self._node = NodeService(self.repo.db)
        return self._node

    def api(self, platform: str):
        svc = self._api_configs.get(platform)
        if svc is None:
            from .api_config_service import ApiConfigService
            svc = ApiConfigService(self.repo, platform)
            self._api_configs[platform] = svc
        return svc

    # ---- 配置变更审计 ----
    def audit(self, key: str, category: str, from_value, to_value,
              result: str = AUDIT_SUCCESS, detail: str = "",
              sensitive: bool = False) -> None:
        """记录一条配置变更审计（值已掩码）。审计失败不影响主流程。"""
        try:
            with self.repo.db.transaction() as c:
                c.execute(
                    """INSERT INTO config_change_logs
                       (key,category,from_value,to_value,result,detail,created_at)
                       VALUES(?,?,?,?,?,?,?)""",
                    (key, category, _mask_for_audit(key, from_value, force=sensitive),
                     _mask_for_audit(key, to_value, force=sensitive), result, detail,
                     business_now_str()))
        except Exception as exc:  # noqa: BLE001 —— 审计写入失败仅记日志，不阻断业务
            logger.warning("配置审计写入失败（%s）：%s", key, type(exc).__name__)

    def change_history(self, key: str = None, limit: int = 50) -> list:
        """只读返回配置变更审计（掩码后）。"""
        try:
            with self.repo.db.transaction() as c:
                if key:
                    rows = c.execute(
                        "SELECT * FROM config_change_logs WHERE key=? "
                        "ORDER BY id DESC LIMIT ?", (key, limit)).fetchall()
                else:
                    rows = c.execute(
                        "SELECT * FROM config_change_logs ORDER BY id DESC LIMIT ?",
                        (limit,)).fetchall()
            return [dict(r) for r in rows]
        except Exception:  # noqa: BLE001
            return []

    # ---- 节点 wxid ----
    def get_node_wxid(self) -> dict:
        node = self.node.get_node()
        return {"wxid": node.get("wxid", ""), "state": node.get("state", "unconfigured")}

    def set_node_wxid(self, wxid: str, display_name: str = "", note: str = "") -> dict:
        clean = normalize_wxid(wxid)
        if not clean:
            self.audit("node_wxid", "node", "", "", AUDIT_REJECTED, "wxid 为空/纯空格，拒绝")
            return {"ok": False, "error": "节点 wxid 不能为空或纯空格"}
        prev = self.node.get_node().get("wxid", "")
        try:
            result = self.node.configure(clean, display_name=display_name, note=note)
        except Exception as exc:  # noqa: BLE001
            self.audit("node_wxid", "node", prev, clean, AUDIT_REJECTED,
                       "节点配置异常：%s" % type(exc).__name__)
            return {"ok": False, "error": "节点配置失败（详见日志）"}
        self.audit("node_wxid", "node", prev, clean, AUDIT_SUCCESS, "节点 wxid 已配置/更新")
        return {"ok": True, "result": result}

    # ---- 平台 API（密钥/地址） ----
    def get_platform(self, platform: str) -> dict:
        cfg = self.api(platform).get_config()
        return {
            "platform": platform,
            "base_url": cfg.get("base_url", ""),
            "api_key_masked": mask_api_key(cfg.get("api_key", "")),
            "has_key": bool(cfg.get("api_key")),
            "mode": cfg.get("api_mode", "mock"),
            "connection_state": cfg.get("connection_state", "unconfigured"),
            "key_encrypted": bool(cfg.get("key_encrypted")),
        }

    def set_platform(self, platform: str, base_url: str = None, api_key: str = None) -> dict:
        if platform not in SUPPORTED_PLATFORMS:
            return {"ok": False, "error": "未知平台：%s" % platform}
        svc = self.api(platform)
        prev = svc.get_config()
        # 地址校验（validate_base_url 非法会抛/回退，这里显式拦截空/非法）
        if base_url is not None:
            try:
                checked_url = validate_base_url(base_url)
            except Exception:  # noqa: BLE001
                self.audit("api_config:%s:base_url" % platform, "platform",
                           prev.get("base_url", ""), base_url, AUDIT_REJECTED, "地址非法，拒绝")
                return {"ok": False, "error": "平台接口地址非法（须为 http/https URL）"}
        else:
            checked_url = prev.get("base_url", "")
        # 未提供 key 时沿用旧值（get_config 已解密回填）
        checked_key = prev.get("api_key", "") if api_key is None else api_key
        try:
            saved = svc.save_config(checked_url, checked_key)
        except Exception as exc:  # noqa: BLE001 —— DPAPI fail closed 会抛 SecretStoreError
            self.audit("api_config:%s" % platform, "platform",
                       "", "", AUDIT_REJECTED, "安全存储失败，已拒绝保存：%s" % type(exc).__name__,
                       sensitive=True)
            return {"ok": False, "error": "密钥安全存储不可用，已拒绝保存（fail closed，未明文落盘）"}
        self.audit("api_config:%s" % platform, "platform",
                   prev.get("api_key", ""), saved.get("api_key", ""),
                   AUDIT_SUCCESS, "平台配置已更新", sensitive=True)
        return {"ok": True}

    # ---- 同步参数 ----
    def get_sync_interval(self) -> int:
        return self.settings.get_sync_interval()

    def set_sync_interval(self, seconds) -> dict:
        from .settings_service import MIN_SYNC_INTERVAL, MAX_SYNC_INTERVAL
        prev = self.settings.get_sync_interval()
        try:
            value = int(str(seconds).strip())
        except (TypeError, ValueError):
            self.audit("sync_interval_seconds", "sync", prev, seconds,
                       AUDIT_REJECTED, "非整数，拒绝")
            return {"ok": False, "error": "同步间隔必须是整数秒"}
        if value < MIN_SYNC_INTERVAL or value > MAX_SYNC_INTERVAL:
            self.audit("sync_interval_seconds", "sync", prev, value,
                       AUDIT_REJECTED, "超出范围 %d-%d，拒绝" % (MIN_SYNC_INTERVAL, MAX_SYNC_INTERVAL))
            return {"ok": False, "error": "同步间隔须在 %d~%d 秒之间" % (MIN_SYNC_INTERVAL, MAX_SYNC_INTERVAL)}
        saved = self.settings.set_sync_interval(value)
        self.audit("sync_interval_seconds", "sync", prev, saved, AUDIT_SUCCESS, "同步间隔已更新")
        return {"ok": True, "value": saved}

    def get_max_retries(self) -> int:
        return self.settings.get_max_retries()

    def set_max_retries(self, count) -> dict:
        prev = self.settings.get_max_retries()
        try:
            value = int(str(count).strip())
        except (TypeError, ValueError):
            self.audit("max_retries", "send", prev, count, AUDIT_REJECTED, "非整数，拒绝")
            return {"ok": False, "error": "最大重试次数必须是整数"}
        if value < 0 or value > 10:
            self.audit("max_retries", "send", prev, value, AUDIT_REJECTED, "超出 0-10，拒绝")
            return {"ok": False, "error": "最大重试次数须在 0~10 之间"}
        saved = self.settings.set_max_retries(value)
        self.audit("max_retries", "send", prev, saved, AUDIT_SUCCESS, "最大重试次数已更新")
        return {"ok": True, "value": saved}

    # ---- 授权强制校验开关 ----
    def get_enforce_license(self) -> bool:
        return self.settings.get_enforce_license()

    def set_enforce_license(self, enabled: bool) -> dict:
        prev = self.settings.get_enforce_license()
        saved = self.settings.set_enforce_license(bool(enabled))
        self.audit("enforce_license_gate", "security",
                   "on" if prev else "off", "on" if saved else "off",
                   AUDIT_SUCCESS, "授权强制校验开关已%s" % ("开启" if saved else "关闭"))
        return {"ok": True, "value": saved}

    # ---- 真实发送开关（默认关闭＝纯模拟） ----
    def get_real_send(self) -> bool:
        return self.settings.get_real_send()

    def set_real_send(self, enabled: bool) -> dict:
        prev = self.settings.get_real_send()
        saved = self.settings.set_real_send(bool(enabled))
        self.audit("real_send_enabled", "security",
                   "on" if prev else "off", "on" if saved else "off",
                   AUDIT_SUCCESS, "真实发送开关已%s" % ("开启" if saved else "关闭"))
        return {"ok": True, "value": saved}

    # ---- 日志级别 ----
    def get_log_level(self) -> str:
        raw = (self.repo.get_setting(LOG_LEVEL_KEY) or DEFAULT_LOG_LEVEL)
        raw = str(raw).strip().upper()
        return raw if raw in LOG_LEVELS else DEFAULT_LOG_LEVEL

    def set_log_level(self, level: str) -> dict:
        norm = str(level or "").strip().upper()
        if norm not in LOG_LEVELS:
            self.audit("log_level", "runtime", self.get_log_level(), level,
                       AUDIT_REJECTED, "级别非法，拒绝")
            return {"ok": False, "error": "日志级别须为 %s 之一" % "/".join(LOG_LEVELS)}
        prev = self.get_log_level()
        self.repo.set_setting(LOG_LEVEL_KEY, norm)
        self.audit("log_level", "runtime", prev, norm, AUDIT_SUCCESS, "日志级别已更新")
        return {"ok": True, "value": norm}

    def apply_log_level(self) -> int:
        """把持久化的日志级别应用到 root logger（供 app 启动/切换后调用）。"""
        import logging as _logging
        numeric = getattr(_logging, self.get_log_level(), _logging.INFO)
        _logging.getLogger().setLevel(numeric)
        return numeric

    # ---- 恢复默认 ----
    def reset_defaults(self, category: str = None) -> dict:
        """恢复运行/发送/同步类默认（不动节点身份与平台密钥——那些须用户显式清除）。"""
        changed = []
        if category in (None, "sync", "runtime"):
            from ..config import SYNC_INTERVAL_SECONDS
            prev = self.settings.get_sync_interval()
            self.settings.set_sync_interval(SYNC_INTERVAL_SECONDS)
            self.audit("sync_interval_seconds", "sync", prev, SYNC_INTERVAL_SECONDS,
                       AUDIT_SUCCESS, "恢复默认同步间隔")
            changed.append("sync_interval_seconds")
        if category in (None, "send"):
            prev = self.settings.get_max_retries()
            self.settings.set_max_retries(SettingsDefaults.MAX_RETRIES)
            self.audit("max_retries", "send", prev, SettingsDefaults.MAX_RETRIES,
                       AUDIT_SUCCESS, "恢复默认重试上限")
            changed.append("max_retries")
        if category in (None, "security"):
            prev = self.settings.get_enforce_license()
            self.settings.set_enforce_license(False)
            self.audit("enforce_license_gate", "security",
                       "on" if prev else "off", "off", AUDIT_SUCCESS, "恢复默认（关闭强制校验）")
            changed.append("enforce_license_gate")
        if category in (None, "runtime"):
            prev = self.get_log_level()
            self.set_log_level(DEFAULT_LOG_LEVEL)
            changed.append("log_level")
            self.apply_log_level()
        return {"ok": True, "changed": changed}

    # ---- 危险操作前置校验 ----
    def validate_runtime(self) -> dict:
        """返回当前配置是否允许启动执行/发送类危险操作。

        配置无效（节点未配置、授权强制校验开启但未授权等）时 allowed=False 并列出原因。
        上层（调度/发送入口）在放行危险操作前调用；不得绕过。
        """
        reasons = []
        node = self.node.get_node()
        if node.get("state") != "configured" or not normalize_wxid(node.get("wxid", "")):
            reasons.append("节点 wxid 未配置或无效，禁止任务执行")
        if self.get_enforce_license():
            lic = None
            try:
                from .license_service import LicenseService
                lic = LicenseService(self.repo).status(persist=False)
            except Exception:  # noqa: BLE001 —— 校验异常视为不放行（fail closed）
                reasons.append("授权强制校验已开启但授权状态校验异常，禁止执行")
            if lic is not None and not lic.get("licensed"):
                reasons.append("授权强制校验已开启且软件未授权（%s），禁止执行"
                               % lic.get("reason", "unknown"))
        return {"allowed": not reasons, "reasons": reasons}


class SettingsDefaults:
    """集中登记可恢复默认的运行参数（与 settings_service 默认保持一致）。"""
    MAX_RETRIES = 3
    RETRY_BACKOFF = 60
    CLAIM_TIMEOUT = 300
