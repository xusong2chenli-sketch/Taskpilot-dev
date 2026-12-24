# TP-CALLBACK-001 实现说明（内部事件/回调契约）

- 任务来源：docs/development_tasks/TP-ROADMAP-001_剩余阶段连续开发总任务书.md §79-82
- 分支：feature/TP-UI-STD-002-ui004-redesign（本地开发，未提交，待用户确认后统一提交）
- 日期：2026-12-24

## 一、交付内容

| 文件 | 性质 | 说明 |
|---|---|---|
| taskpilot/services/event_bus.py | 新建 | EventBus（订阅/退订/发布/幂等/版本/重入保护/双层脱敏）、事件类型常量、publish_license_state_change 迁移辅助、WebhookForwarder 模拟转发适配层 |
| taskpilot/services/sync_service.py | 修改 | 构造新增可选 events=None；sync_now 完成后发布 task.sync.completed / task.sync.failed（busy 不发；发布失败仅记日志不影响同步） |
| taskpilot/services/scheduler.py | 修改 | 构造新增可选 events=None；run_due 终态事务全部提交后逐任务发布 task.status_changed；进入过发送环节的任务发布 task.send.result；节点/授权门控拦截发布 system.error（每轮一次） |
| tests/test_tp_callback_001.py | 新建 | 26 项功能测试（见测试日志） |
| docs/development_tasks/TP-CALLBACK-001_事件契约.md | 新建 | 事件封套模型、五类事件 payload 契约、总线机制、接入点、测试清单 |
| docs/test_logs/test_TP-CALLBACK-001_20261224.log | 新建 | 专项/回归/全量执行记录 |

## 二、契约要点（详见事件契约文档）

1. **事件封套**：event_id（uuid4，幂等键）、event_type、event_version（总线内单调，乱序过滤依据）、occurred_at（Asia/Shanghai）、source、payload（脱敏后）。
2. **错误隔离**：逐订阅方 try/except；单订阅方异常只记日志，不影响其他订阅方，不改变 publish 返回值；发布全部位于核心事务提交之后——回调内任何异常不会回滚任务/同步事务（有测试证明）。
3. **防重复触发**：已发布 event_id 有界集合（LRU 4096）幂等丢弃；WebhookForwarder 按 event_id 去重。
4. **超时**：订阅方同步执行，单回调软超时告警（默认 5s，不强杀线程——文档明示订阅方应自管耗时）；总线不自动重投（at-most-once，防副作用重复）。
5. **脱敏**：双层——sanitize_payload 键剔除 + 对字符串值内容再跑 sanitize_text（reason/detail 自由文本内嵌 `api_key=…` 形态同样被打码）；手拼事件重投递路径同样过滤。
6. **重入保护**：回调内再 publish 嵌套深度上限 3，防死循环。
7. **兼容**：events 缺省 None＝零行为变化（专项测试覆盖未注入路径）。

## 三、真实/模拟区分（全局规范 §4）

- 事件总线：真实实现（进程内）。
- task.send.result：当前全部来自 MockWeComSender，payload.simulated=True 如实标注，**非真实企业微信发送结果**。
- WebhookForwarder：**模拟适配层**（simulated=True）。外部 Webhook 对端契约未提供——真实外呼属挂阻塞项，未接入、未验证、不得宣称已具备外部回调能力。

## 四、验证

- 专项 26/26 OK；受影响四套件 172/172 OK；全量 943 项仅 4 项既有 UI 遗留失败（与本轮改动文件不相交，基线一致）。
- 详见 docs/test_logs/test_TP-CALLBACK-001_20261224.log。

## 五、遗留与后续

- UI 层事件接线（工作台订阅展示）归 TP-NOTIFY-001 消费方实现；LicenseService 调用方按需用 publish_license_state_change。
- 真实 Webhook 出站（HTTPS+签名+对端格式）待对端契约（阻塞）。
- outbox 可靠投递（订阅方持久化）本阶段不建（契约 §定位），如需归后续阶段。
