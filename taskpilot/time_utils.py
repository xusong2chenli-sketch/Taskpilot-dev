"""统一业务时区工具（TP-API-001-R3 P1，0.1.8-R3）。

任务书 §3：
- 业务时区**固定 Asia/Shanghai**（zoneinfo），不依赖电脑系统当前时区；
- ISO-8601 / 带 Z / 带 offset / 无时区时间字符串的解析规则明确；
- 有时区时间一律转换到 Asia/Shanghai；
- 无时区时间按接口文档/真实证据规定的时区解释：两平台已取证/文档口径
  均为北京时间（sxjob created_at 带 Z 为 UTC 例外——带时区按其 offset 解析），
  无时区字符串按 Asia/Shanghai 解释（依据记录于
  docs/时区统一设计说明_TP-API-001-R3.md，如真实取证推翻只改本模块）；
- 内部存储沿用既有 naive 格式 "%Y-%m-%dT%H:%M:%S"，但语义**固定为
  Asia/Shanghai 墙上时间**（兼容策略：零迁移、历史数据不漂移——既有
  数据本就产生于 Asia/Shanghai 环境；调度/日志/下次执行时间统一口径）；
- 展示层直接使用存储值（已是上海时间），无需再转换。

核心保证：同一接口时间字符串在 UTC / Asia/Shanghai / America/Los_Angeles
等任何系统时区下解析结果**完全一致**（绝不使用裸 astimezone()/now()）。
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    BUSINESS_TZ = ZoneInfo("Asia/Shanghai")
except ZoneInfoNotFoundError:
    # Windows 无系统 tzdata 且未安装 tzdata 包时的等效回退：
    # 中国自 1991 年起不实行夏令时，Asia/Shanghai 恒为 UTC+08:00，
    # 对业务日期（当前及历史存量数据）与 ZoneInfo 结果完全一致。
    BUSINESS_TZ = timezone(timedelta(hours=8), "Asia/Shanghai")
BUSINESS_TZ_NAME = "Asia/Shanghai"
STORAGE_FORMAT = "%Y-%m-%dT%H:%M:%S"   # 与 scheduler.SCHEDULED_AT_FORMAT 一致


def business_now() -> datetime:
    """当前业务时间（aware，Asia/Shanghai）——替代 datetime.now()。"""
    return datetime.now(tz=BUSINESS_TZ)


def business_now_str() -> str:
    """当前业务时间的存储格式字符串（naive 形态、上海语义）。"""
    return business_now().strftime(STORAGE_FORMAT)


def to_business_naive(value) -> str:
    """接口时间字符串 → Asia/Shanghai naive 存储格式（R3 统一入口）。

    规则（任务书 §3）：
    - 空/None → 原样返回空串（引擎按既有空值策略处理）；
    - ISO-8601 带 offset（含 Z/z）→ 按其 offset 解析后转 Asia/Shanghai；
    - 无时区 → 按 Asia/Shanghai 解释（平台文档口径，见模块 docstring），
      仅归一格式，不做任何时移；
    - 非法字符串 → 原样返回（引擎记格式错误，不猜测、不静默改值）。

    与系统时区无关：不使用裸 astimezone()（R2 缺陷修复点）。"""
    text = str(value or "").strip()
    if not text:
        return text
    iso = text
    if iso.endswith(("Z", "z")):
        iso = iso[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return text
    if dt.tzinfo is None:
        # 无时区：按业务时区解释（墙上时间不变，仅附加时区语义）
        dt = dt.replace(tzinfo=BUSINESS_TZ)
    return dt.astimezone(BUSINESS_TZ).strftime(STORAGE_FORMAT)


def to_business_iso(value) -> str:
    """接口时间字符串 → 带 +08:00 的 ISO-8601（内部优先带时区口径，
    供追溯字段/报告使用；非法/空原样返回）。"""
    text = str(value or "").strip()
    if not text:
        return text
    iso = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return text
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BUSINESS_TZ)
    return dt.astimezone(BUSINESS_TZ).isoformat(timespec="seconds")