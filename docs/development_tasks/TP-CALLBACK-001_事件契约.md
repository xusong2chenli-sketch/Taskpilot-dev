# TP-CALLBACK-001 内部事件/回调契约（总路线 §79-82）

状态：本地开发中（2026-12-24）｜分支：feature/TP-UI-STD-002-ui004-redesign
外部 Webhook：对端契约未提供（挂阻塞）——本阶段只实现内部事件总线 + 模拟转发适配层（simulated=True），不做任何真实外呼。

## 1. 事件模型（EventEnvelope）

每条事件为 dict：
- `event_id`：uuid4 hex（幂等键主体，订阅方按 event_id 去重）
- `event_type`：见 §2
- `event_version`：int（同类事件全局单调序号，总线内自增，供乱序检测/订阅方丢弃旧版本）
- `occurred_at`：Asia/Shanghai 业务时间字符串
- `source`：产生模块（sync/scheduler/license/system/webhook_forwarder）
- `payload`：脱敏后数据（发布前经 security_utils.sanitize_payload 全递归过滤；Key/密码/wxid 标识/手机号等剔除或掩码）

## 2. 事件类型与 payload 契约

| event_type | 触发点 | payload 关键字段 |
|---|---|---|
| task.sync.completed | SyncService.sync_now 成功返回后 | result 摘要计数（inserted/updated/failed/skipped_*、simulated）、busy 标志不单发 |
| task.sync.failed | sync_now 返回 failed>0 | errors（kind+已脱敏 reason，最多前 3 条）、simulated |
| task.status_changed | 调度终态事务后逐任务 | task_id、status（simulated/failed/retry_wait/needs_review/intercepted/pending）、success、attempt、detail 脱敏 |
| license.state_changed | LicenseService 状态变化（激活/失效/宽限） | state、reason 脱敏 |
| system.error | 调度门控拦截、总线内部异常等 | where、reason 脱敏 |

## 3. 总线机制（EventBus）

- subscribe(event_type 或 "*", callback, subscriber_id=None) → subscription_id；unsubscribe(subscription_id)。
- publish(envelope)：**错误隔离**——逐订阅方 try/except，单个订阅方异常只记日志（logger.exception 脱敏），不影响其他订阅方，更不影响发布方核心事务（发布动作本身在核心事务提交之后，回调失败不回滚任务）。
- **防重复触发**：总线内维护已发布 event_id 集合（LRU 上限 4096），同 event_id 重复 publish 直接返回 0（幂等丢弃）。
- 乱序：event_version 单调递增，订阅方按 §1 字段自行丢弃旧版本；总线提供 `last_version(event_type)`。
- 超时：订阅方同步执行，单回调软超时 `slow_callback_seconds`（默认 5s，超时仅告警日志，不强杀线程——同步回调无法安全中断，文档明示订阅方应自管耗时）。重试：总线**不自动重试订阅方**（at-most-once，防止副作用重复）；需要可靠投递的订阅方自行持久化 outbox。模拟 Webhook 转发层（WebhookForwarder，simulated=True）实现：失败退避重试 ≤3 次 + event_id 幂等键 + 重试仍失败落盘 pending 队列。
- 日志脱敏：所有总线日志经 sanitize_text；payload 打印前 sanitize_payload。

## 4. 接入点（生产代码，全部可选注入，默认 None=行为零变化）

- `SyncService.__init__(..., events=None)`；`sync_now()` 返回前按 result 发布 task.sync.completed / task.sync.failed（busy 时不发）。
- `TaskScheduler.__init__(..., events=None)`；`run_due()` 每个 outcome 终态事务提交后发布 task.status_changed；门控拦截发布 system.error（每轮至多一次）。
- `LicenseService`：state_changed 由 `status()` 调用方在检测到状态迁移时发布（避免高频轮询刷屏）；提供 `publish_state_change(bus, old, new)` 辅助函数，仅在 old!=new 时发一条。
- 现有构造点（ui/main_window.py、workers.py 等）本轮**不强制接线**——UI 接线属后续阶段（NOTIFY-001 通知消费方）；本阶段以总线+契约+测试为准，UI 集成在 NOTIFY-001 落地。

## 5. 测试清单（tests/test_tp_callback_001.py，全 mock/本地）

订阅/退订、通配订阅；订阅方异常隔离（坏订阅方不影响好订阅方与发布方返回值）；event_id 重复 publish 幂等丢弃；版本号单调与乱序订阅方过滤；payload 脱敏（Key/wxid/手机号不出现在 envelope 与日志）；sync 成功/失败/busy 发布口径；调度逐任务 task.status_changed 口径；门控拦截 system.error；LicenseService 迁移才发布；转发层重试与耗尽落 pending（模拟）；回调内再 publish 不死循环（重入保护）。

## 6. 交付与验收口径

- 事件契约（本文件）＋实现＋重复/乱序/失败测试＋测试日志。
- 真实外部 Webhook 未接入（对端契约缺失挂阻塞），文档必须标注"模拟转发层，非真实回调"。
