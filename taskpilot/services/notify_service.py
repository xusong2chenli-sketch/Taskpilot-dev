"""TP-NOTIFY-001 通知机制（总路线 §84-87）。

定位：订阅 TP-CALLBACK-001 事件总线（task.sync.failed / task.send.result /
task.status_changed(needs_review) / license.state_changed / system.error），
按可配置规则生成应用内通知与必要的系统通知。

硬性要求落实（任务书 §86）：
- 渠道可配置：app_settings 单键 notify_config（JSON），分类/渠道开关。
- 频率控制：每分类每分钟上限（rate_limit_per_minute），超限直接不落库不外显。
- 重复通知抑制：同 dedup_key 在抑制窗口内合并计数，不重复打扰。
- 敏感内容隐藏：标题/正文只取事件负载摘要字段并再过 sanitize_text；
  不得把完整任务内容或客户信息放进系统通知（正文硬截断 200 字）。
- 通知失败不得影响任务执行：handle_event 全量 try/except，任何异常只记
  日志；事件总线本身已保证回调异常不影响发布方（双保险）。

线程模型：事件可能在后台 worker 线程发布（sync/scheduler），本服务只写
SQLite（短事务），不触碰 Qt 对象；UI 侧用 QTimer 轮询 pending 记录再展示，
天然线程安全。
"""
import json
import logging
from datetime import datetime, timedelta

from ..security_utils import sanitize_text
from ..time_utils import business_now, business_now_str
from .event_bus import (EVENT_LICENSE_STATE_CHANGED, EVENT_SYSTEM_ERROR,
                        EVENT_TASK_SEND_RESULT, EVENT_TASK_STATUS_CHANGED,
                        EVENT_TASK_SYNC_FAILED)

logger = logging.getLogger(__name__)

CONFIG_KEY = "notify_config"
NOTIFY_VERSION = 1
MAX_BODY = 200
NOW_STR_FMT = "%Y-%m-%dT%H:%M:%S"  # 与 notifications.created_at 存储口径一致

# 六大通知分类（任务书 §85 五类场景 + 发送成功拆分）
CAT_SYNC_ERROR = "sync_error"          # 同步异常
CAT_SEND_SUCCESS = "send_success"      # 发送成功（含模拟标注）
CAT_SEND_FAILED = "send_failed"        # 发送失败
CAT_REVIEW_PENDING = "review_pending"  # 待人工确认
CAT_LICENSE_REMINDER = "license_reminder"  # 授权到期/状态提醒
CAT_SYSTEM_ERROR = "system_error"      # 系统异常

ALL_CATEGORIES = (CAT_SYNC_ERROR, CAT_SEND_SUCCESS, CAT_SEND_FAILED,
                  CAT_REVIEW_PENDING, CAT_LICENSE_REMINDER, CAT_SYSTEM_ERROR)

CATEGORY_LABELS = {
    CAT_SYNC_ERROR: "同步异常", CAT_SEND_SUCCESS: "发送成功",
    CAT_SEND_FAILED: "发送失败", CAT_REVIEW_PENDING: "待人工确认",
    CAT_LICENSE_REMINDER: "授权提醒", CAT_SYSTEM_ERROR: "系统异常",
}

DEFAULT_CONFIG = {
    "version": NOTIFY_VERSION,
    "enabled": True,
    "channels": {"in_app": True, "system_tray": True},
    "categories": {c: {"enabled": True, "tray": c != CAT_SEND_SUCCESS}
                   for c in ALL_CATEGORIES},
    "suppress_window_seconds": 300,   # 同类去重抑制窗口
    "rate_limit_per_minute": 6,       # 每分类每分钟上限
    "license_reminder_days": 7,       # 授权到期前 N 天提醒
}


def _clamp_int(value, lo, hi, default):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def merge_config(raw) -> dict:
    """把存储/传入的部分配置与默认值合并，非法值钳制，绝不抛异常。"""
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))  # 深拷贝
    if not isinstance(raw, dict):
        return cfg
    if isinstance(raw.get("enabled"), bool):
        cfg["enabled"] = raw["enabled"]
    ch = raw.get("channels")
    if isinstance(ch, dict):
        for k in cfg["channels"]:
            if isinstance(ch.get(k), bool):
                cfg["channels"][k] = ch[k]
    cats = raw.get("categories")
    if isinstance(cats, dict):
        for c in ALL_CATEGORIES:
            v = cats.get(c)
            if isinstance(v, dict):
                if isinstance(v.get("enabled"), bool):
                    cfg["categories"][c]["enabled"] = v["enabled"]
                if isinstance(v.get("tray"), bool):
                    cfg["categories"][c]["tray"] = v["tray"]
    cfg["suppress_window_seconds"] = _clamp_int(
        raw.get("suppress_window_seconds"), 30, 86400,
        DEFAULT_CONFIG["suppress_window_seconds"])
    cfg["rate_limit_per_minute"] = _clamp_int(
        raw.get("rate_limit_per_minute"), 1, 60,
        DEFAULT_CONFIG["rate_limit_per_minute"])
    cfg["license_reminder_days"] = _clamp_int(
        raw.get("license_reminder_days"), 1, 30,
        DEFAULT_CONFIG["license_reminder_days"])
    return cfg


class NotificationService:
    """事件 → 通知规则引擎。持久化 notifications 表，UI 轮询展示。"""

    def __init__(self, repo, bus=None, config=None, clock=None):
        """repo: TaskRepository（借 db.transaction 写库）；
        bus: EventBus 实例（None 则不自动订阅）；
        config: 覆盖初始配置（dict，与默认合并）；
        clock: 可注入取时间函数（返回 datetime，测试用）。"""
        self.repo = repo
        self.clock = clock or business_now
        self._cfg_override = config
        self.created_count = 0  # 便于测试与 UI 计数（非线程精确，仅提示用）
        if bus is not None:
            self.subscribe(bus)

    # ---- 配置 ----
    def get_config(self) -> dict:
        raw = None
        try:
            stored = self.repo.get_setting(CONFIG_KEY)
            if stored:
                raw = json.loads(stored)
        except Exception as e:  # noqa: BLE001 —— 配置损坏回退默认，不影响业务
            logger.warning("notify_config 解析失败，使用默认：%s", e)
        base = merge_config(raw)
        if self._cfg_override:
            override = dict(base)
            override.update({k: v for k, v in self._cfg_override.items()
                             if k in ("enabled",)})
            return merge_config(override)
        return base

    def update_config(self, partial: dict) -> dict:
        """合并保存通知配置（本配置不含任何凭据，无需掩码）。"""
        current = self.get_config()
        if partial:
            for key in ("enabled", "channels", "categories",
                        "suppress_window_seconds", "rate_limit_per_minute",
                        "license_reminder_days"):
                if key in partial:
                    current[key] = partial[key]
        merged = merge_config(current)
        self.repo.set_setting(CONFIG_KEY, json.dumps(merged, ensure_ascii=False))
        self._cfg_override = None
        return merged

    # ---- 事件订阅 ----
    def subscribe(self, bus, subscriber_id="notify"):
        # EventBus 以 subscription_id 为键，多类型订阅必须用唯一键（否则互相覆盖）
        for et in (EVENT_TASK_SYNC_FAILED, EVENT_TASK_SEND_RESULT,
                   EVENT_TASK_STATUS_CHANGED, EVENT_LICENSE_STATE_CHANGED,
                   EVENT_SYSTEM_ERROR):
            bus.subscribe(et, self._on_event, subscriber_id=f"{subscriber_id}:{et}")

    def _on_event(self, event: dict):
        """回调入口：任何异常只记日志，绝不向外抛（通知失败不影响任务执行）。"""
        try:
            self.handle_event(event)
        except Exception as e:  # noqa: BLE001
            logger.error("通知处理异常（已隔离，不影响业务）：%s",
                         sanitize_text(str(e))[:200])

    def handle_event(self, event: dict):
        """把一条事件按规则映射为通知记录。返回 notification id 或 None。"""
        if not isinstance(event, dict):
            return None
        et = str(event.get("event_type") or "")
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        cfg = self.get_config()
        if not cfg["enabled"] or not cfg["channels"].get("in_app", True):
            return None
        if et == EVENT_TASK_SYNC_FAILED:
            return self._emit(cfg, CAT_SYNC_ERROR,
                              title="平台数据同步失败",
                              body=self._sync_error_body(payload),
                              dedup_key=f"{CAT_SYNC_ERROR}",
                              level="error")
        if et == EVENT_SYSTEM_ERROR:
            where = sanitize_text(str(payload.get("where") or "unknown"))[:80]
            return self._emit(cfg, CAT_SYSTEM_ERROR,
                              title=f"系统异常：{where}",
                              body=self._brief(payload.get("reason")),
                              dedup_key=f"{CAT_SYSTEM_ERROR}:{where}",
                              level="error")
        if et == EVENT_LICENSE_STATE_CHANGED:
            old = str(payload.get("old") or "")
            new = str(payload.get("new") or "")
            if new and new != "ok":
                return self._emit(cfg, CAT_LICENSE_REMINDER,
                                  title="授权状态变化",
                                  body=f"授权状态由 {old or '未知'} 变为 {new}，请检查激活状态。",
                                  dedup_key=f"{CAT_LICENSE_REMINDER}:{new}",
                                  level="warn")
            return None  # 恢复正常等迁移不弹通知
        if et == EVENT_TASK_SEND_RESULT:
            task_id = payload.get("task_id")
            status = str(payload.get("send_status") or "")
            simulated = bool(payload.get("simulated"))
            attempt = payload.get("attempt") or 1
            base = f"任务 #{task_id}（第 {attempt} 次）"
            if status == "simulated":
                return self._emit(cfg, CAT_SEND_SUCCESS,
                                  title="任务发送成功（模拟）",
                                  body=f"{base} 模拟发送成功。真实企业微信发送尚未接入，"
                                       f"此记录不代表真实发送。",
                                  dedup_key=f"{CAT_SEND_SUCCESS}:{task_id}:{attempt}",
                                  level="info", extra={"simulated": True})
            if status == "failed":
                return self._emit(cfg, CAT_SEND_FAILED,
                                  title="任务发送失败",
                                  body=f"{base} 发送失败：{self._brief(payload.get('detail'))}",
                                  dedup_key=f"{CAT_SEND_FAILED}:{task_id}",
                                  level="error", extra={"simulated": simulated})
            return None  # retry_wait 等中间态不打扰
        if et == EVENT_TASK_STATUS_CHANGED:
            if str(payload.get("status") or "") == "needs_review":
                task_id = payload.get("task_id")
                return self._emit(cfg, CAT_REVIEW_PENDING,
                                  title="任务待人工确认",
                                  body=f"任务 #{task_id} 执行结果不确定，已转待人工确认，"
                                       f"请在工作台核验。",
                                  dedup_key=f"{CAT_REVIEW_PENDING}:{task_id}",
                                  level="warn")
            return None
        return None

    # ---- 授权到期提醒（由 UI 定时读取 license status 后调用）----
    def check_license_reminder(self, status: dict) -> int:
        """license_service.status() 结果 → 到期前 N 天提醒；同一天去重（抑制窗口）。
        返回 1 表示本次新建了提醒记录。"""
        if not isinstance(status, dict):
            return 0
        cfg = self.get_config()
        if not cfg["enabled"]:
            return 0
        expires_at = status.get("expires_at")
        if not expires_at:
            return 0
        try:
            exp = datetime.strptime(str(expires_at)[:19], NOW_STR_FMT)
        except ValueError:
            return 0
        now = self.clock()
        if exp <= now:
            return 0  # 已过期由 state_changed 通知负责，此处只做到期前预警
        days_left = (exp - now).days
        if days_left > cfg["license_reminder_days"]:
            return 0
        day = business_now_str()[:10]
        before = self.created_count
        nid = self._emit(cfg, CAT_LICENSE_REMINDER,
                         title="授权即将到期",
                         body=f"授权将于 {str(expires_at)[:10]} 到期（剩余约 {days_left} 天），"
                              f"请及时续期。",
                         dedup_key=f"{CAT_LICENSE_REMINDER}:expiring:{day}",
                         level="warn", suppress_any=True)
        # created_count 仅新建时 +1；抑制合并返回旧 id 不算新提醒
        return 1 if nid and self.created_count > before else 0

    # ---- 核心落库：抑制 + 限频 + 渠道 ----
    def _emit(self, cfg, category, title, body, dedup_key, level="info", extra=None,
              suppress_any=False):
        cat_cfg = cfg["categories"].get(category, {})
        if not cat_cfg.get("enabled", True):
            return None
        title = sanitize_text(str(title))[:120]
        body = sanitize_text(str(body))[:MAX_BODY]
        now_dt = self.clock()
        now_iso = now_dt.strftime(NOW_STR_FMT)
        cutoff = (now_dt - timedelta(seconds=cfg["suppress_window_seconds"])).strftime(NOW_STR_FMT)
        rate_cutoff = (now_dt - timedelta(seconds=60)).strftime(NOW_STR_FMT)
        new_id = None
        with self.repo.db.transaction() as conn:
            # 1) 重复抑制：同 key 未读/已展示记录 → 合并计数，不新增。
            #    suppress_any=True 用于"按日去重"类提醒（dedup_key 已含日期），
            #    不受窗口限制，全天仅一条。
            if suppress_any:
                row = conn.execute(
                    "SELECT id FROM notifications WHERE dedup_key=? "
                    "AND status IN ('pending','shown') ORDER BY id DESC LIMIT 1",
                    (dedup_key,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT id, suppress_count FROM notifications "
                    "WHERE dedup_key=? AND status IN ('pending','shown') AND created_at>=? "
                    "ORDER BY id DESC LIMIT 1", (dedup_key, cutoff)).fetchone()
            if row:
                conn.execute("UPDATE notifications SET suppress_count=suppress_count+1 "
                             "WHERE id=?", (row["id"],))
                logger.info("通知抑制合并：%s（id=%s）", dedup_key, row["id"])
                return row["id"]
            # 2) 频率控制：该分类最近 60 秒新建数达上限 → 丢弃（记日志不落库）
            n_recent = conn.execute(
                "SELECT COUNT(*) c FROM notifications WHERE category=? AND created_at>=?",
                (category, rate_cutoff)).fetchone()["c"]
            if n_recent >= cfg["rate_limit_per_minute"]:
                logger.warning("通知限频丢弃：%s（近 60 秒已 %s 条）", category, n_recent)
                return None
            channels = []
            if cfg["channels"].get("in_app", True):
                channels.append("in_app")
            if cfg["channels"].get("system_tray") and cat_cfg.get("tray", False):
                channels.append("system_tray")
            conn.execute(
                "INSERT INTO notifications(category, event_level, title, body, dedup_key, "
                "channels, status, extra, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (category, level, title, body, dedup_key,
                 json.dumps(channels, ensure_ascii=False), "pending",
                 json.dumps(extra or {}, ensure_ascii=False), now_iso))
            new_id = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
        self.created_count += 1
        return new_id

    # ---- UI 消费接口 ----
    def poll_pending(self, limit=20):
        """取 pending 通知并标记 shown（UI 线程调用；worker 线程写入）。"""
        with self.repo.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM notifications WHERE status='pending' "
                "ORDER BY id LIMIT ?", (limit,)).fetchall()
            ids = [r["id"] for r in rows]
            if ids:
                conn.execute(
                    "UPDATE notifications SET status='shown', shown_at=? "
                    "WHERE id IN (%s)" % ",".join("?" * len(ids)),
                    [business_now_str()] + ids)
        return [self._to_dict(r) for r in rows]

    def recent(self, limit=50):
        with self.repo.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [self._to_dict(r) for r in rows]

    def unread_count(self) -> int:
        """未读 = 未弹出(pending) + 已弹出未查看(shown)。"""
        with self.repo.db.transaction() as conn:
            r = conn.execute("SELECT COUNT(*) c FROM notifications "
                             "WHERE status IN ('pending','shown')").fetchone()
        return int(r["c"])

    def mark_all_read(self) -> int:
        """通知中心打开/手动标记：全部置为已读。"""
        with self.repo.db.transaction() as conn:
            cur = conn.execute("UPDATE notifications SET status='read' "
                               "WHERE status IN ('pending','shown')")
            return cur.rowcount

    @staticmethod
    def _to_dict(row) -> dict:
        d = dict(row)
        try:
            d["channels"] = json.loads(d.get("channels") or "[]")
        except ValueError:
            d["channels"] = []
        try:
            d["extra"] = json.loads(d.get("extra") or "{}")
        except ValueError:
            d["extra"] = {}
        return d

    # ---- 工具 ----
    @staticmethod
    def _brief(value) -> str:
        return sanitize_text(str(value or "").strip())[:100] or "无详情"

    @staticmethod
    def _sync_error_body(payload: dict) -> str:
        parts = [f"{k}={payload[k]}" for k in
                 ("fetched", "inserted", "updated", "failed", "skipped") if k in payload]
        sim = "（模拟数据源）" if payload.get("simulated") else ""
        errs = payload.get("errors")
        reasons = ""
        if isinstance(errs, list) and errs:
            reasons = "；".join(sanitize_text(str(e.get("reason", "")))[:80]
                                for e in errs[:3] if isinstance(e, dict))
        return f"同步{sim}：{' '.join(parts)}" + (f"。{reasons}" if reasons else "")
