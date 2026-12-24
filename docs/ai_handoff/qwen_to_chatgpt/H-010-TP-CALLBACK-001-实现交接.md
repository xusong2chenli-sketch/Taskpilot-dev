# H-010 TP-CALLBACK-001 内部事件/回调契约实现交接

- 交接编号：H-010
- 关联任务：TP-CALLBACK-001（TP-ROADMAP-001 §79-82）
- 提交方：Qwen
- 创建日期：2026-12-24
- 状态：待 ChatGPT 审核
- 分支：feature/TP-UI-STD-002-ui004-redesign
- 本地 HEAD（完整 40 位）：6f7f8becbb6d67ba786c23e90b7253093e31b6e8
- 工作区状态：本阶段及此前多个阶段（GROUP/API-002/LIC/SEC/SET/CALLBACK）改动均**未提交**——按用户指令"全部开发完成并经用户确认后统一提交 Git"，本轮无新 Commit，提交后回填 SHA。

---

## 一、本阶段完成内容

1. **事件总线（真实实现，进程内）**：taskpilot/services/event_bus.py
   - subscribe（含 "*" 通配）/ unsubscribe / publish / make_event / publish_simple
   - 错误隔离：逐订阅方 try/except，坏订阅方不影响其他订阅方与发布方返回值；异常日志经脱敏记录于 bus.last_error
   - 防重复触发：event_id 有界 LRU（4096）幂等丢弃，返回 (delivered, "duplicate")
   - 乱序处理：event_version 总线内单调递增，订阅方可比较丢弃旧版本
   - 重入保护：回调内再发布嵌套深度上限 3（防死循环）
   - 双层脱敏：sanitize_payload 键剔除 + 字符串值内容 sanitize_text 扫描（reason/detail 内嵌 api_key=… 亦被打码）；手拼事件重投递路径同样过滤
   - 超时：单回调软超时告警（同步回调不可安全强杀，契约明示订阅方自管耗时）；at-most-once 不自动重投（防副作用重复）
2. **五类事件契约**：docs/development_tasks/TP-CALLBACK-001_事件契约.md（封套字段、payload 口径、接入点、测试清单）
3. **生产接入点（可选注入，缺省零行为变化）**：
   - SyncService：sync_now 后发 task.sync.completed / task.sync.failed（busy 不发；发布异常仅记日志）
   - TaskScheduler：run_due 全部终态事务提交后逐任务发 task.status_changed；进入发送环节者发 task.send.result（含异常→needs_review 路径）；节点/授权门控发 system.error（每轮一次）
   - LicenseService 侧：提供 publish_license_state_change(bus, old, new)——迁移才发布，轮询不刷屏
4. **模拟 Webhook 转发层**：WebhookForwarder（simulated=True；失败退避重试≤max_retries、event_id 幂等、耗尽落 pending 队列；无任何真实网络请求）

## 二、测试证据

- 专项：tests/test_tp_callback_001.py **26/26 OK**（订阅/退订、错误隔离、重复发布幂等、版本乱序、载荷脱敏、busy 不发、未注入零变化、回调异常不回滚任务事务、门控 system.error、发送结果口径、授权迁移、转发重试/耗尽/幂等、重入保护）
- 受影响回归：test_api_sync + test_scheduler_extended + test_tp001r3 + test_tp_api_002 **172/172 OK**
- 全量：**943 项，仅 4 项既有 UI 遗留失败**（test_system_states_truthful、test_ui_std002_redesign ×3——与本轮改动文件不相交，历史基线一致，归 TP-UI 线）
- 日志：docs/test_logs/test_TP-CALLBACK-001_20261224.log

## 三、真实 / 模拟 / 阻塞声明

| 项 | 定性 |
|---|---|
| 内部事件总线、订阅/退订、错误隔离、幂等、脱敏 | 真实实现，已测试 |
| task.send.result 数据源 | 全部 MockWeComSender，payload.simulated=True，非真实企微发送 |
| 外部 Webhook（HTTPS 出站+签名+对端格式） | **未接入，挂阻塞**——对端契约未提供（同 TP-API-002 阻塞口径）；WebhookForwarder 仅为可测试模拟适配层 |
| UI 层事件消费/通知 | 本阶段未接线（归 TP-NOTIFY-001） |

## 四、请 ChatGPT 审核要点

1. 事件契约 §2 类型划分与 payload 口径是否满足 §79-82"任务同步、状态变化、发送结果、授权状态、异常事件"五类覆盖要求。
2. "回调失败不得破坏核心事务"的验证方式（发布点在事务提交后 + 专项测试 test_callback_failure_does_not_break_sync / test_callback_exception_does_not_break_tasks）是否可接受。
3. at-most-once + 订阅方自管 outbox 的语义取舍是否符合后续 NOTIFY/OPS 阶段需要。
4. 外部 Webhook 挂阻塞（仅内部接口+模拟层）的处理是否符合任务书"无对端契约时只实现可测试内部接口"的授权口径。

## 五、下一阶段

TP-NOTIFY-001（§84-87，通知渠道）——将订阅本总线事件作为触发源；待 H-010 审核意见若含契约修订将先行调整。
