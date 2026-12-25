"""应用设置服务（0.1.1 新增）：基于 app_settings 表的键值读写与校验。"""
import logging
from ..config import SYNC_INTERVAL_SECONDS
from ..repository import TaskRepository

logger = logging.getLogger(__name__)

SYNC_INTERVAL_KEY = "sync_interval_seconds"
MIN_SYNC_INTERVAL = 5      # 下限：防止过于频繁的空转
MAX_SYNC_INTERVAL = 3600   # 上限：1 小时

def clamp_sync_interval(value) -> int:
    """把任意输入钳制为合法同步间隔（秒）。非法输入回退默认值并记录日志。"""
    try:
        seconds = int(str(value).strip())
    except (TypeError, ValueError):
        logger.warning("同步间隔非法（%r），回退默认 %s 秒", value, SYNC_INTERVAL_SECONDS)
        return SYNC_INTERVAL_SECONDS
    if seconds < MIN_SYNC_INTERVAL:
        logger.warning("同步间隔 %s 秒低于下限，钳制为 %s 秒", seconds, MIN_SYNC_INTERVAL)
        return MIN_SYNC_INTERVAL
    if seconds > MAX_SYNC_INTERVAL:
        logger.warning("同步间隔 %s 秒高于上限，钳制为 %s 秒", seconds, MAX_SYNC_INTERVAL)
        return MAX_SYNC_INTERVAL
    return seconds

class SettingsService:
    def __init__(self, repo: TaskRepository):
        self.repo = repo

    def get_sync_interval(self) -> int:
        raw = self.repo.get_setting(SYNC_INTERVAL_KEY)
        if raw is None:
            return SYNC_INTERVAL_SECONDS
        return clamp_sync_interval(raw)

    def set_sync_interval(self, seconds) -> int:
        value = clamp_sync_interval(seconds)
        self.repo.set_setting(SYNC_INTERVAL_KEY, str(value))
        return value

    # ---- 0.1.2 调度可靠性配置 ----
    # 兼容约定：库中无 max_retries 设置时返回 0（不重试，与 0.1.1 失败即终态语义一致，
    # 保证旧测试与旧数据行为不变）；应用启动时写入默认 3 启用重试。
    MAX_RETRIES_KEY = "max_retries"
    RETRY_BACKOFF_KEY = "retry_backoff_seconds"
    CLAIM_TIMEOUT_KEY = "claim_timeout_seconds"
    DEFAULT_MAX_RETRIES = 3
    DEFAULT_RETRY_BACKOFF = 60      # 线性退避基数：第 n 次重试等待 n×60 秒
    DEFAULT_CLAIM_TIMEOUT = 300     # 认领超时阈值：须大于真实发送最大耗时（见文档警示）

    def _get_int_setting(self, key: str, default: int, minimum: int, maximum: int) -> int:
        raw = self.repo.get_setting(key)
        if raw is None:
            return default
        try:
            value = int(str(raw).strip())
        except (TypeError, ValueError):
            logger.warning("设置 %s 非法（%r），回退默认 %s", key, raw, default)
            return default
        return max(minimum, min(maximum, value))

    def get_max_retries(self) -> int:
        return self._get_int_setting(self.MAX_RETRIES_KEY, 0, 0, 10)

    def set_max_retries(self, count) -> int:
        try:
            value = max(0, min(10, int(str(count).strip())))
        except (TypeError, ValueError):
            logger.warning("最大重试次数非法（%r），回退默认 %s", count, self.DEFAULT_MAX_RETRIES)
            value = self.DEFAULT_MAX_RETRIES
        self.repo.set_setting(self.MAX_RETRIES_KEY, str(value))
        return value

    def get_retry_backoff(self) -> int:
        return self._get_int_setting(self.RETRY_BACKOFF_KEY, self.DEFAULT_RETRY_BACKOFF, 1, 3600)

    def get_claim_timeout(self) -> int:
        return self._get_int_setting(self.CLAIM_TIMEOUT_KEY, self.DEFAULT_CLAIM_TIMEOUT, 10, 86400)

    # ---- TP-SEC-001：授权强制校验开关 ----
    # 默认关闭（开发测试模式：占位授权不拦截任务执行，不影响既有测试与功能）。
    # 开启后：调度器每轮执行前校验软件授权状态，未授权/校验异常一律拦截（fail closed）。
    ENFORCE_LICENSE_KEY = "enforce_license_gate"

    def get_enforce_license(self) -> bool:
        raw = self.repo.get_setting(self.ENFORCE_LICENSE_KEY)
        return str(raw or "").strip().lower() in ("1", "true", "on", "yes")

    def set_enforce_license(self, enabled) -> bool:
        value = bool(enabled)
        self.repo.set_setting(self.ENFORCE_LICENSE_KEY, "1" if value else "0")
        logger.info("授权强制校验开关已%s（发送门控%s生效）",
                    "开启" if value else "关闭", "即将" if value else "已取消")
        return value

    # ---- 真实发送开关（用户批准新增，默认关闭＝纯模拟，行为与旧版一致） ----
    # 开启后：调度/手动执行经 GuardedSender 守卫后由 RoutingSender 路由到
    # AutoWeComSender（模拟人工键鼠在企业微信窗口内搜索群并粘贴发送）。
    REAL_SEND_KEY = "real_send_enabled"

    def get_real_send(self) -> bool:
        raw = self.repo.get_setting(self.REAL_SEND_KEY)
        return str(raw or "").strip().lower() in ("1", "true", "on", "yes")

    def set_real_send(self, enabled) -> bool:
        value = bool(enabled)
        self.repo.set_setting(self.REAL_SEND_KEY, "1" if value else "0")
        logger.warning("真实发送开关已%s（开启后消息将真实出现在企业微信群中）",
                       "开启" if value else "关闭")
        return value

    def ensure_app_defaults(self) -> None:
        """应用启动时写入默认配置（仅缺失时写，不覆盖用户已有设置）。"""
        if self.repo.get_setting(self.MAX_RETRIES_KEY) is None:
            self.repo.set_setting(self.MAX_RETRIES_KEY, str(self.DEFAULT_MAX_RETRIES))
        if self.repo.get_setting(SYNC_INTERVAL_KEY) is None:
            self.repo.set_setting(SYNC_INTERVAL_KEY, str(SYNC_INTERVAL_SECONDS))