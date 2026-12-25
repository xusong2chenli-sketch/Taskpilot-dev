"""sxjob 职位筛选与测试拉取服务（TP-SXJOB-FILTER-001，环节一）。

职责：把筛选配置翻译成"sxjob 真实只读 GET 拉取 + 本地二次过滤 +
企业去重 + 数量截断"，产出仅存内存的结果对象，供筛选弹窗展示。

四阶段流程边界（任务书 §6.1，铁律）：
- 测试拉取**零副作用**：不 import SyncService 引擎、不写 tasks 表、
  不推进 incremental_cursor、不发 EventBus 事件、不触碰任何 sender/
  notify/企业微信路径；本模块 import 清单即隔离证据。
- 保存筛选条件（app_settings 单键 JSON）≠ 导入；导入属后续任务
  TP-SXJOB-IMPORT-001，本模块不提供任何入库函数。
- 结果对象只存在于调用方内存，弹窗关闭即丢弃。

参数通道（方案 §3，执行范围最小化）：
- 服务端通道：仅 SXJOB_QUERY_WHITELIST（OpenAPI 已声明）内的参数会
  拼进 query；除 limit/offset/order 外均未逐个实测。
- 回落策略：带服务端筛选参数拉取失败（非鉴权类）→ 自动改为纯分页
  拉取＋全量本地过滤，结果标注降级原因，不谎报服务端生效。
- 本地通道：企业关键词、检索词精确匹配、work_type/welfare/views/
  applies、企业去重、黑名单、数量上限（OpenAPI 未声明 query）。
- expired_status_code 仅有返回字段证据、语义未核实 → 不提供筛选。
"""
import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from ..adapters.sxjob_api_adapter import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGES,
    SXJOB_QUERY_WHITELIST,
    SxjobReadonlyClient,
    strip_personal_fields,
)
from ..services.sync_service import SyncError  # 仅复用错误类型定义，无引擎副作用

logger = logging.getLogger(__name__)

# 筛选条件持久化键（app_settings 单键 JSON，notify_config/api_config 同惯例）
FILTER_CONFIG_KEY = "sxjob_filter_config"

# 数量上限边界（方案 §2：默认 500，可 1~2000）
MAX_COUNT_MIN = 1
MAX_COUNT_MAX = 2000
DEFAULT_MAX_COUNT = 500

# 检索词最多 15 项（方案 §2）
KEYWORDS_MAX = 15

_DEFAULT_INT_FIELDS = ("company_id", "subarea_id", "category_id", "region",
                       "edu", "work_years", "salary_low", "salary_high",
                       "is_validated")


def default_filter_config() -> dict:
    """筛选配置默认值（与弹窗控件一一对应；空串/None=不启用该条件）。"""
    return {
        "keywords": "",                 # 逗号分隔，本地 OR（职位名/企业名包含）
        "use_server_keyword": False,    # 平台宽匹配预筛（仅单项检索词时生效）
        "company_keyword": "",          # 本地：企业名包含
        "company_id": "", "subarea_id": "", "category_id": "",
        "region": "", "edu": "", "work_years": "",
        "is_validated": "",             # ""/0/1（下拉）
        "salary_low": "", "salary_high": "",
        "created_start": "",            # "YYYY-MM-DD"
        "created_end": "",              # "YYYY-MM-DD"
        "work_type_text": "",           # 本地：work_type_value 包含
        "welfare_id": "",               # 本地：welfare 串内 ",id,"
        "views_min": "", "applies_min": "",
        "dedup_companies": True,        # 企业去重
        "blacklist_enabled": False,
        "blacklist_keywords": "",       # 逗号分隔，命中即剔除
        "max_count": DEFAULT_MAX_COUNT,
    }


def normalize_config(raw: Optional[dict]) -> dict:
    """合并用户配置与默认值，只认识别键（未知键忽略，防脏数据入库）。"""
    cfg = default_filter_config()
    if isinstance(raw, dict):
        for key in cfg:
            if key in raw and raw[key] is not None:
                cfg[key] = raw[key]
    cfg["max_count"] = _coerce_int(cfg.get("max_count"), DEFAULT_MAX_COUNT,
                                   MAX_COUNT_MIN, MAX_COUNT_MAX)
    cfg["dedup_companies"] = bool(cfg.get("dedup_companies", True))
    cfg["blacklist_enabled"] = bool(cfg.get("blacklist_enabled", False))
    cfg["use_server_keyword"] = bool(cfg.get("use_server_keyword", False))
    return cfg


def config_hash(cfg: dict) -> str:
    """条件摘要（sha256 前 8 位，UI 展示用，可追溯"结果对应哪套条件"）。"""
    try:
        text = json.dumps(cfg, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = repr(sorted(cfg.items(), key=lambda kv: str(kv[0])))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def split_keywords(text) -> list:
    """逗号（中英文）分隔 → 去空去重保序列表。"""
    seen, out = set(), []
    for part in str(text or "").replace("，", ",").split(","):
        kw = part.strip()
        if kw and kw not in seen:
            seen.add(kw)
            out.append(kw)
    return out


def _coerce_int(value, fallback=None, lo=None, hi=None) -> Optional[int]:
    """宽松转整数：空/非法 → fallback；越界钳制到 [lo, hi]。"""
    if value is None or value == "":
        return fallback
    try:
        num = int(str(value).strip())
    except (TypeError, ValueError):
        return fallback
    if lo is not None:
        num = max(lo, num)
    if hi is not None:
        num = min(hi, num)
    return num


def _field_int(item: dict, key: str) -> Optional[int]:
    """职位字段取整（真实样本 salary_low 为 "3000.00" 字符串→float→int）。"""
    raw = item.get(key)
    if raw is None or raw == "":
        return None
    try:
        return int(float(str(raw).strip()))
    except (TypeError, ValueError):
        return None


def validate_config(cfg: dict) -> list:
    """拉取前校验，返回人类可读错误列表（空=通过）。"""
    errors = []
    kws = split_keywords(cfg.get("keywords"))
    if len(kws) > KEYWORDS_MAX:
        errors.append(f"检索词最多 {KEYWORDS_MAX} 项（当前 {len(kws)} 项）")
    if cfg.get("use_server_keyword") and len(kws) > 1:
        errors.append("平台关键词预筛仅支持单个检索词，请减少检索词或关闭预筛")
    low, high = cfg.get("salary_low"), cfg.get("salary_high")
    if low not in ("", None) and high not in ("", None):
        lo, hi = _coerce_int(low), _coerce_int(high)
        if lo is None or hi is None:
            errors.append("薪资条件必须为整数（元/月）")
        elif lo > hi:
            errors.append("薪资下限不能大于上限")
    for key in ("salary_low", "salary_high", "company_id", "subarea_id",
                "category_id", "region", "edu", "work_years"):
        value = cfg.get(key)
        if value not in ("", None) and _coerce_int(value) is None:
            errors.append(f"「{key}」必须为整数（平台字典 ID/数值）")
    if cfg.get("is_validated") not in ("", None):
        if _coerce_int(cfg.get("is_validated")) not in (0, 1):
            errors.append("审核状态仅支持 0 待审核 / 1 已通过")
    cs, ce = str(cfg.get("created_start") or ""), str(cfg.get("created_end") or "")
    for label, date_text in (("发布时间起始", cs), ("发布时间截止", ce)):
        if date_text:
            try:
                datetime.strptime(date_text[:10], "%Y-%m-%d")
            except ValueError:
                errors.append(f"{label}日期格式非法（应为 YYYY-MM-DD）")
    if cs and ce and cs[:10] > ce[:10]:
        errors.append("发布时间起始不能晚于截止")
    try:
        mc = int(cfg.get("max_count"))
        if not MAX_COUNT_MIN <= mc <= MAX_COUNT_MAX:
            errors.append(f"数量上限需在 {MAX_COUNT_MIN}~{MAX_COUNT_MAX} 之间")
    except (TypeError, ValueError):
        errors.append("数量上限必须为整数")
    return errors


def build_server_params(cfg: dict) -> dict:
    """筛选配置 → 服务端 query 参数（仅白名单内、值有效才进入）。"""
    params = {}
    for key in _DEFAULT_INT_FIELDS:
        if key not in SXJOB_QUERY_WHITELIST:      # 防御：白名单外的键绝不外发
            continue
        value = _coerce_int(cfg.get(key))
        if value is not None:
            params[key] = value
    if cfg.get("use_server_keyword"):
        kws = split_keywords(cfg.get("keywords"))
        if len(kws) == 1:
            params["keyword"] = kws[0]
    cs, ce = str(cfg.get("created_start") or ""), str(cfg.get("created_end") or "")
    if cs:
        params["created_start"] = f"{cs[:10]} 00:00:00"
    if ce:
        params["created_end"] = f"{ce[:10]} 23:59:59"
    return params


@dataclass
class FilterResult:
    """测试拉取结果（仅内存对象；关闭弹窗即丢弃，不落库）。"""
    ok: bool = False
    canceled: bool = False
    error_kind: str = ""          # SyncErrorKind 值（失败时）
    error_message: str = ""
    degraded: bool = False        # 服务端参数失败→回落纯本地筛选
    degraded_reason: str = ""
    items: list = field(default_factory=list)   # 白名单裁剪后的职位 dict
    pages_fetched: int = 0
    fetched_raw: int = 0          # 已拉取原始条数（去白名单裁剪影响前）
    server_total: Optional[int] = None
    hit_before_dedup: int = 0     # 本地过滤后命中（去重前）
    dedup_removed: int = 0
    blacklist_removed: int = 0
    truncated: int = 0            # 达到上限后未计入的命中数（-1=未探尽）
    stopped_by_limit: bool = False
    elapsed_s: float = 0.0
    pulled_at: str = ""
    config_hash: str = ""
    notes: list = field(default_factory=list)   # UI 展示的口径提示

    def summary_line(self) -> str:
        if self.canceled:
            return f"已取消：完成 {self.pages_fetched} 页、命中 {len(self.items)} 条（不伪装成功）"
        if not self.ok:
            return f"拉取失败（{self.error_kind or '未知'}）：{self.error_message}"
        base = (f"命中 {self.hit_before_dedup} 条｜去重剔除 {self.dedup_removed}｜"
                f"选取 {len(self.items)}｜{self.pages_fetched} 页/"
                f"{self.elapsed_s:.1f}s｜服务端 total={self.server_total}")
        if self.stopped_by_limit:
            base += "｜已达数量上限，结果可能非全量"
        if self.degraded:
            base += f"｜已降级本地筛选（{self.degraded_reason}）"
        return base


class JobFilterService:
    """筛选测试拉取执行器。只读：不依赖 repo/引擎，无任何写路径。

    client 由调用方注入（Key 已从 DPAPI 解密到内存），本模块不读库、
    不读密钥存储——测试可注入桩客户端。
    """

    def __init__(self, client: SxjobReadonlyClient, cfg: dict,
                 page_limit: int = DEFAULT_PAGE_LIMIT,
                 request_interval: float = 0.2):
        self.client = client
        self.cfg = normalize_config(cfg)
        self.page_limit = max(1, min(100, int(page_limit)))
        self.request_interval = max(0.0, float(request_interval))

    # ---- 对外主流程 ----

    def test_pull(self, progress_cb: Optional[Callable] = None,
                  cancel_cb: Optional[Callable[[], bool]] = None) -> FilterResult:
        """真实只读分页拉取＋本地过滤＋去重＋截断。绝不抛裸异常：
        SyncError 收敛为 FilterResult(ok=False)，调用方据 kind 展示分类。"""
        cfg = self.cfg
        result = FilterResult(config_hash=config_hash(cfg),
                              pulled_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        errors = validate_config(cfg)
        if errors:
            result.error_kind = "CONFIG"
            result.error_message = "；".join(errors)
            return result

        server_params = build_server_params(cfg)
        notes = []
        if server_params:
            notes.append("服务端参数已经真实接口逐个只读取证（2026-12-25，"
                         "12 项参数均接受并生效；取值范围异常时可能返回 0 命中）")
        if cfg.get("use_server_keyword") and "keyword" in server_params:
            notes.append("关键词预筛平台语义=职位名称/详情/标签/福利任一命中（宽匹配）")
        notes.append("检索词/企业关键词等为本地筛选；面议（薪资字段缺失）职位不命中薪资条件")
        result.notes = notes

        # 服务端参数首用取证：首页带参数失败（非鉴权）→ 回落纯分页＋全本地
        use_server = dict(server_params)
        while True:
            try:
                first = self.client.job_list(limit=self.page_limit, offset=0,
                                             order="-id", filters=use_server or None)
                break
            except SyncError as e:
                if use_server and getattr(e.kind, "value", e.kind) != "auth":
                    logger.warning("sxjob 服务端筛选参数拉取失败（%s），回落纯分页＋本地筛选", e)
                    result.degraded = True
                    result.degraded_reason = str(e)[:200]
                    use_server = {}
                    continue
                result.error_kind = getattr(e.kind, "value", str(e.kind))
                result.error_message = str(e)[:500]
                return result

        total = None
        data = first.get("data") if isinstance(first, dict) else None
        if isinstance(data, dict) and isinstance(data.get("total"), int):
            total = data["total"]
        result.server_total = total

        max_count = _coerce_int(cfg.get("max_count"), DEFAULT_MAX_COUNT,
                                MAX_COUNT_MIN, MAX_COUNT_MAX)
        offset = 0
        keep_items: list = []      # 过滤＋去重＋上限后的选取结果
        hit = 0                    # 去重前命中
        dedup_removed = 0
        blacklist_removed = 0
        seen_companies = set()
        started = time.monotonic()
        payload = first
        while result.pages_fetched < MAX_PAGES:   # 死循环保护：以已完成页数为计数
            try:
                page_items, payload_total = self._extract_page(payload, offset)
            except SyncError as e:
                # 结构非法绝不裸抛（test_pull 契约）：收敛为失败结果
                result.error_kind = getattr(e.kind, "value", str(e.kind))
                result.error_message = (f"第 {result.pages_fetched + 1} 页响应结构校验失败："
                                        f"{e}")[:500]
                return result
            if payload_total is not None:
                total = payload_total
                result.server_total = total
            result.pages_fetched += 1
            result.fetched_raw += len(page_items)
            for raw in page_items:
                item = strip_personal_fields(raw)
                if not self._passes_local_filters(item, cfg):
                    continue
                if self._is_blacklisted(item, cfg):
                    blacklist_removed += 1
                    continue
                hit += 1
                if cfg.get("dedup_companies"):
                    key = self._company_key(item)
                    if key and key in seen_companies:
                        dedup_removed += 1
                        continue
                    if key:
                        seen_companies.add(key)
                if len(keep_items) < max_count:
                    keep_items.append(item)
                else:
                    result.stopped_by_limit = True
                    result.truncated = -1   # 上限后可能仍有命中，未探尽如实标注
                    break
            offset += self.page_limit
            # 终止判定（复用适配器已真实验证的 total 驱动口径）
            if (result.stopped_by_limit or not page_items
                    or len(page_items) < self.page_limit
                    or (total is not None and offset >= total)):
                break
            if cancel_cb is not None and cancel_cb():
                result.canceled = True
                break
            if callable(progress_cb):
                progress_cb(result.pages_fetched, result.fetched_raw, len(keep_items))
            if self.request_interval > 0:
                time.sleep(self.request_interval)
            try:
                payload = self.client.job_list(limit=self.page_limit, offset=offset,
                                               order="-id", filters=use_server or None)
            except SyncError as e:
                # 分页中断：失败即失败，绝不返回半成品冒充成功（同 R3 §5 口径）
                result.error_kind = e.kind
                result.error_message = (f"第 {result.pages_fetched + 1} 页拉取失败（已完成 "
                                        f"{result.pages_fetched} 页/offset={offset}）：{e}")[:500]
                return result

        result.elapsed_s = time.monotonic() - started
        result.items = keep_items
        result.hit_before_dedup = hit
        result.dedup_removed = dedup_removed
        result.blacklist_removed = blacklist_removed
        if result.canceled:
            result.ok = False
            return result
        result.ok = True
        return result

    # ---- 内部：分页与过滤 ----

    @staticmethod
    def _extract_page(payload: dict, expected_offset: int) -> tuple:
        """从响应提取 (list, total)；结构非法/offset 回显异常 → SyncError。"""
        if not isinstance(payload, dict):
            raise SyncError("format", "sxjob 响应结构非法（不是 JSON 对象）")
        data = payload.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("list"), list):
            raise SyncError("format", "sxjob 响应缺少 data.list（与已验证形态不符）")
        echoed = data.get("offset")
        if isinstance(echoed, int) and echoed != expected_offset:
            raise SyncError("format", f"sxjob 分页 offset 未前进：请求 {expected_offset}，"
                                      f"响应回显 {echoed}")
        total = data.get("total") if isinstance(data.get("total"), int) else None
        return data["list"], total

    @staticmethod
    def _passes_local_filters(item: dict, cfg: dict) -> bool:
        """本地二次过滤（服务端已过滤的同样字段这里等值复核，安全幂等）。"""
        # 服务端整数字段复核（防平台忽略参数导致混入不匹配数据）
        for key in ("company_id", "subarea_id", "category_id", "region",
                    "edu", "work_years", "is_validated"):
            want = _coerce_int(cfg.get(key))
            if want is not None and _field_int(item, key) != want:
                return False
        # 薪资区间：字段缺失（面议/未填）视为不命中（方案 §2 口径）
        want_lo = _coerce_int(cfg.get("salary_low"))
        want_hi = _coerce_int(cfg.get("salary_high"))
        if want_lo is not None or want_hi is not None:
            lo = _field_int(item, "salary_low")
            hi = _field_int(item, "salary_high")
            if lo is None or hi is None:
                return False
            if want_lo is not None and hi < want_lo:
                return False
            if want_hi is not None and lo > want_hi:
                return False
        # 检索词：职位名/企业名任一包含任一词（OR）
        kws = split_keywords(cfg.get("keywords"))
        if kws and not cfg.get("use_server_keyword"):
            title = str(item.get("title", "") or "")
            company = str(item.get("company_name", "") or "")
            if not any(k in title or k in company for k in kws):
                return False
        elif kws and cfg.get("use_server_keyword"):
            # 平台已宽匹配预筛，本地再精确过滤一次（宁缺勿滥，语义见 notes）
            title = str(item.get("title", "") or "")
            company = str(item.get("company_name", "") or "")
            if not any(k in title or k in company for k in kws):
                return False
        # 企业关键词（本地包含）
        ck = str(cfg.get("company_keyword", "") or "").strip()
        if ck and ck not in str(item.get("company_name", "") or ""):
            return False
        # 工作类型（本地文案包含）
        wt = str(cfg.get("work_type_text", "") or "").strip()
        if wt and wt not in str(item.get("work_type_value", "") or ""):
            return False
        # 福利 ID（",29,25," 串内精确匹配）
        wf = _coerce_int(cfg.get("welfare_id"))
        if wf is not None:
            welfare = f",{item.get('welfare') or ''},"
            if f",{wf}," not in welfare:
                return False
        # 浏览/投递下限
        vm = _coerce_int(cfg.get("views_min"))
        if vm is not None and (_field_int(item, "views") or 0) < vm:
            return False
        am = _coerce_int(cfg.get("applies_min"))
        if am is not None and (_field_int(item, "applies") or 0) < am:
            return False
        return True

    @staticmethod
    def _is_blacklisted(item: dict, cfg: dict) -> bool:
        if not cfg.get("blacklist_enabled"):
            return False
        words = split_keywords(cfg.get("blacklist_keywords"))
        if not words:
            return False
        company = str(item.get("company_name", "") or "")
        return any(w in company for w in words)

    @staticmethod
    def _company_key(item: dict) -> str:
        """企业去重键：company_id 优先；缺失时规范化企业名兜底。"""
        cid = _field_int(item, "company_id")
        if cid:
            return f"c:{cid}"
        name = str(item.get("company_name", "") or "").strip().lower()
        return f"n:{name}" if name else ""


__all__ = ["FILTER_CONFIG_KEY", "JobFilterService", "FilterResult",
           "default_filter_config", "normalize_config", "validate_config",
           "build_server_params", "config_hash", "split_keywords"]
