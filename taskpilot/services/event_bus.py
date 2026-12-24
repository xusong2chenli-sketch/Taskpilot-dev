"""TP-CALLBACK-001 内部事件总线（总路线 §79-82）。

定位：任务同步、任务状态变化、发送结果、授权状态、异常事件五类内部事件的
统一发布/订阅契约。纯进程内实现，不建平行持久化体系（订阅方需要可靠投递
时自行落 outbox，见 docs/development_tasks/TP-CALLBACK-001_事件契约.md）。

外部 Webhook：对端契约未提供，属挂阻塞项。本模块只提供 WebhookForwarder
**模拟转发适配层**（simulated=True），不做任何真实外呼，不得据此声称
外部回调已接入。

安全设计（全局规范 §6 优先）：
- publish 前对 payload 全递归脱敏（sanitize_payload），日志一律经
  sanitize_text；发布方即使传入含 Key/wxid 的原始 dict，落到订阅方与
  日志的也只有脱敏结果。
- 错误隔离：逐订阅方 try/except，单个订阅方异常只记日志，不影响其他
  订阅方，也不改变 publish 返回值；发布动作设计在核心事务提交之后，
  回调内任何异常都不会回滚任务状态。
- 重入保护：订阅回调内再次 publish 同一事件不死循环（已发布 event_id
  幂等丢弃 + 深度上限）。

投递语义：at-most-once（总线不自动重投订阅方，防止副作用重复触发）。
"""
import logging
import threading
import uuid
from collections import OrderedDict

from ..security_utils import sanitize_payload, sanitize_text
from ..time_utils import business_now_str

logger = logging.getLogger(__name__)


def _sanitize_strings(obj, _depth: int = 0):
    """对结构中的**字符串值内容**再做一次自由文本脱敏（sanitize_text）。

    sanitize_payload 按敏感键名剔除，但像 reason/detail 这类普通键下的
    自由文本可能内嵌 api_key=xxx 等凭据形态，必须逐串扫描（任务书：日志
    与事件负载同源脱敏）。非字符串原样保留。"""
    if _depth > 12:
        return "[已省略：嵌套过深]"
    if isinstance(obj, dict):
        return {k: _sanitize_strings(v, _depth + 1) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_strings(v, _depth + 1) for v in obj]
    if isinstance(obj, str):
        return sanitize_text(obj)
    return obj

# ---- 事件类型常量（与事件契约 §2 一一对应） ----
EVENT_TASK_SYNC_COMPLETED = "task.sync.completed"
EVENT_TASK_SYNC_FAILED = "task.sync.failed"
EVENT_TASK_STATUS_CHANGED = "task.status_changed"
EVENT_TASK_SEND_RESULT = "task.send.result"
EVENT_LICENSE_STATE_CHANGED = "license.state_changed"
EVENT_SYSTEM_ERROR = "system.error"

ALL_EVENT_TYPES = (
    EVENT_TASK_SYNC_COMPLETED, EVENT_TASK_SYNC_FAILED, EVENT_TASK_STATUS_CHANGED,
    EVENT_TASK_SEND_RESULT, EVENT_LICENSE_STATE_CHANGED, EVENT_SYSTEM_ERROR,
)

SEEN_LIMIT = 4096            # 已发布 event_id 有界保留上限（LRU 淘汰）
PUBLISH_DEPTH_LIMIT = 3      # 回调内再发布的最大嵌套深度
SLOW_CALLBACK_SECONDS = 5.0  # 单订阅方软超时告警阈值（同步回调不可强杀，仅告警）


class EventBus:
    """进程内事件总线：subscribe / unsubscribe / publish。

    - event_type 传 "*" 表示订阅全部事件。
    - publish 返回 (delivered_count, dropped_reason)：dropped_reason 为
      "duplicate"（重复 event_id）或 "" （正常）。
    """

    def __init__(self, seen_limit: int = SEEN_LIMIT,
                 slow_callback_seconds: float = SLOW_CALLBACK_SECONDS):
        self._lock = threading.RLock()
        self._subs = OrderedDict()   # subscription_id -> (event_type, callback, name)
        self._seen = OrderedDict()   # event_id -> True（幂等去重）
        self._seen_limit = int(seen_limit)
        self._slow = float(slow_callback_seconds)
        self._version = 0            # 总线内单调事件版本（乱序检测依据）
        self._local = threading.local()
        self._last_error = None      # 最近一次订阅方异常（只读诊断用，已脱敏）

    # ---- 订阅管理 ----

    def subscribe(self, event_type, callback, subscriber_id=None):
        """注册订阅方，返回 subscription_id（用于退订）。

        event_type 必须是字符串；"*" 订阅全部。重复 subscriber_id 允许
        （各自独立订阅），退订按 subscription_id 精确移除。
        """
        if not isinstance(event_type, str) or not event_type:
            raise ValueError("event_type 必须是非空字符串（或 '*'）")
        if not callable(callback):
            raise ValueError("callback 必须可调用")
        sub_id = subscriber_id or f"sub-{uuid.uuid4().hex[:12]}"
        with self._lock:
            self._subs[sub_id] = (event_type, callback, getattr(callback, "__name__", repr(callback)))
        logger.info("事件订阅：%s -> %s", event_type, sub_id)
        return sub_id

    def unsubscribe(self, subscription_id) -> bool:
        """退订。返回是否真实移除（重复退订幂等返回 False）。"""
        with self._lock:
            removed = self._subs.pop(subscription_id, None) is not None
        if removed:
            logger.info("事件退订：%s", subscription_id)
        return removed

    def subscribers(self):
        """当前订阅列表（诊断/测试用）。"""
        with self._lock:
            return [(sid, et) for sid, (et, _cb, _n) in self._subs.items()]

    # ---- 发布 ----

    def make_event(self, event_type, source, payload=None):
        """构造事件封套（契约 §1）。payload 在此处即完成脱敏。"""
        with self._lock:
            self._version += 1
            version = self._version
        return {
            "event_id": uuid.uuid4().hex,
            "event_type": event_type,
            "event_version": version,
            "occurred_at": business_now_str(),
            "source": str(source or ""),
            "payload": _sanitize_strings(sanitize_payload(payload or {})),
        }

    def publish(self, event: dict) -> tuple:
        """投递事件。见类 docstring；返回 (delivered, dropped_reason)。"""
        if not isinstance(event, dict):
            logger.warning("事件发布被拒绝：非 dict（%s）", type(event).__name__)
            return (0, "invalid_event")
        event_id = event.get("event_id") or ""
        event_type = event.get("event_type") or ""
        if not event_id or not event_type:
            logger.warning("事件发布被拒绝：缺少 event_id/event_type")
            return (0, "invalid_event")

        depth = getattr(self._local, "depth", 0)
        if depth >= PUBLISH_DEPTH_LIMIT:
            logger.warning("事件发布嵌套超过 %s 层，拒绝（防回调重入死循环）", PUBLISH_DEPTH_LIMIT)
            return (0, "reentry_guard")

        with self._lock:
            if event_id in self._seen:
                logger.debug("事件 %s 重复发布，幂等丢弃", event_id)
                return (0, "duplicate")
            self._seen[event_id] = True
            while len(self._seen) > self._seen_limit:
                self._seen.popitem(last=False)
            targets = [(sid, cb, name) for sid, (et, cb, name) in self._subs.items()
                       if et == event_type or et == "*"]

        # 重投递时把 payload 再脱敏一次（防御调用方绕过 make_event 手拼事件）
        safe_event = dict(event)
        safe_event["payload"] = _sanitize_strings(sanitize_payload(safe_event.get("payload") or {}))

        delivered = 0
        self._local.depth = depth + 1
        try:
            for sid, cb, name in targets:
                try:
                    cb(dict(safe_event))
                    delivered += 1
                except Exception as exc:  # noqa: BLE001 —— 契约：错误隔离，绝不影响他人
                    reason = sanitize_text(f"{type(exc).__name__}: {exc}")[:300]
                    with self._lock:
                        self._last_error = {"subscriber": sid, "reason": reason}
                    logger.exception("事件订阅方异常（已隔离，不影响其他订阅方与主流程）：%s -> %s",
                                     name, sid)
        finally:
            self._local.depth = depth
        return (delivered, "")

    def publish_simple(self, event_type, source, payload=None):
        """构造并发布一步到位的便捷入口（生产接入点使用）。"""
        return self.publish(self.make_event(event_type, source, payload))

    @property
    def last_version(self) -> int:
        with self._lock:
            return self._version

    @property
    def last_error(self):
        with self._lock:
            return dict(self._last_error) if self._last_error else None


class WebhookForwarder:
    """外部 Webhook 转发适配层（**模拟实现**，simulated=True）。

    对端契约未提供（阻塞项），本类只演示投递语义：失败退避重试 ≤max_retries
    次、按 event_id 幂等、重试耗尽落 pending 队列，供后续真实实现替换。
    绝不发起真实网络请求。
    """

    def __init__(self, sink=None, max_retries: int = 3, backoff: float = 0.0,
                 on_drop=None):
        self.sink = sink or (lambda ev: None)
        self.max_retries = max(0, int(max_retries))
        self.backoff = float(backoff)
        self.on_drop = on_drop
        self.sent = []          # 成功投递的事件 event_id
        self.pending = []       # 重试耗尽后落 pending 的事件
        self.attempts = {}      # event_id -> 尝试次数
        self.simulated = True

    def forward(self, event: dict) -> str:
        """转发单事件。返回 delivered/pending/duplicate。"""
        eid = event.get("event_id") or ""
        if not eid or eid in self.sent:
            return "duplicate"
        attempts = 0
        while True:
            attempts += 1
            self.attempts[eid] = attempts
            try:
                self.sink(dict(event))
                self.sent.append(eid)
                logger.info("Webhook 转发成功（模拟）：%s", eid)
                return "delivered"
            except Exception as exc:  # noqa: BLE001
                logger.warning("Webhook 转发失败（模拟，第 %s 次）：%s",
                               attempts, sanitize_text(str(exc))[:200])
                if attempts > self.max_retries:
                    break
                if self.backoff:
                    import time as _t
                    _t.sleep(self.backoff)
        self.pending.append(event)
        if self.on_drop:
            self.on_drop(dict(event))
        return "pending"


def publish_license_state_change(bus, old_state, new_state, source="license"):
    """TP-CALLBACK-001：授权状态**迁移**才发布 license.state_changed。

    高频轮询 status() 不重复发事件；old_state == new_state 时为空操作。
    返回 publish 结果或 None（未注入总线/无迁移）。
    """
    if bus is None or old_state == new_state:
        return None
    return bus.publish_simple(EVENT_LICENSE_STATE_CHANGED, source,
                              {"old": str(old_state or ""), "new": str(new_state or "")})
