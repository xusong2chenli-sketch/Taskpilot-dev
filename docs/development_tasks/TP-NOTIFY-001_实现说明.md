# TP-NOTIFY-001 通知机制 实现说明

- 任务编号：TP-NOTIFY-001（TP-ROADMAP-001 §84-87）
- 实施日期：2026-12-24
- 分支：feature/TP-UI-STD-002-ui004-redesign（本地开发，按用户指令暂不提交 Git）
- 基准 Commit：6f7f8becbb6d67ba786c23e90b7253093e31b6e8
- 状态：本地开发完成，待 ChatGPT 独立审核

---

## 1. 目标与范围

为 TaskPilot 建立应用内通知机制：订阅 TP-CALLBACK-001 内部事件总线的五类事件，按可配置规则生成通知，经 SQLite 持久化后由 UI 展示（应用内通知中心 + Windows 系统托盘气泡），并提供通知设置界面。

范围边界（重要）：

- **已实现**：应用内通知（通知中心列表、未读徽标）、系统通知（托盘气泡，`QSystemTrayIcon.showMessage`，真实 Windows 托盘 API）、通知规则引擎（分类/渠道开关、重复抑制、频率限制）、通知设置 UI。
- **未实现、挂阻塞**：企业微信/飞书等外部 IM 渠道推送——依赖 TP-API-002 同源的外部契约缺失与真实企微发送未接入（ISS-002），本阶段不伪造外部渠道。任务书 §84"企微/飞书通知"中的外部推送部分按"无对端契约时只实现可测试内部接口"口径处理。

## 2. 架构与数据流

```
事件总线 EventBus（TP-CALLBACK-001）
  task.sync.failed / task.send.result / task.status_changed / license.state_changed / system.error
        │ subscribe（NotificationService.handle_event，回调内全量 try/except）
        ▼
规则引擎 notify_service.NotificationService
  分类映射 → 渠道开关 → 敏感内容脱敏（sanitize_text + 正文硬截断 200 字）
  → 重复抑制（dedup_key + 抑制窗口）→ 频率限制（每分类每分钟上限）
        │ 短事务写 SQLite（不触碰 Qt 对象，线程安全）
        ▼
notifications 表（status: pending → shown → read）
        │ QTimer 3000ms 轮询 pending（UI 线程）
        ▼
主窗口 _poll_notifications
  → QSystemTrayIcon.showMessage（channels 含 system_tray 且分类 tray=True 时）
  → topbar.set_unread(unread_count()) 未读徽标
  → NotificationDialog 通知中心（recent 50 / 刷新 / 全部已读 / 设置入口）
```

设计要点：

- **线程模型**：事件可能在后台 worker 线程发布（sync/scheduler），服务只写 SQLite 短事务；UI 侧用 QTimer 轮询展示，天然线程安全，不需要跨线程 Qt 信号。
- **失败隔离双保险**：handle_event 内部全量 try/except（异常只记日志），事件总线本身也保证订阅方异常不影响发布方——通知故障绝不影响任务执行。
- **授权状态迁移发布点**：位于 `main_window._refresh_license_badges`——比较新旧状态，仅在变化时调用 `publish_license_state_change`，轮询不刷屏；同时调用 `check_license_reminder` 做到期前预警。

## 3. 数据库变更（SCHEMA_VERSION 8 → 9）

新增表（taskpilot/database.py）：

```sql
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    event_level TEXT NOT NULL DEFAULT 'info',
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    dedup_key TEXT NOT NULL,
    channels TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'pending',
    extra TEXT NOT NULL DEFAULT '{}',
    suppress_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    shown_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_notify_status ON notifications(status, id);
CREATE INDEX IF NOT EXISTS idx_notify_dedup ON notifications(dedup_key, created_at);
```

迁移（taskpilot/migrations.py）：`_migrate_8_to_9` 建表+两索引；空库路径同步补播种子配置键 `notify_config`。

## 4. 通知分类与事件映射

| 分类键 | 标签 | 触发事件与条件 | 级别 | 说明 |
|---|---|---|---|---|
| sync_error | 同步异常 | task.sync.failed | error | 含平台与原因摘要 |
| send_success | 发送成功 | task.send.result 且 send_status=="simulated" | info | **标题与正文强制标注"模拟"**，extra.simulated=True，明示非真实发送 |
| send_failed | 发送失败 | task.send.result 且 send_status=="failed" | error | retry_wait 等中间态**不通知**（不打扰） |
| review_pending | 待人工确认 | task.status_changed 且 status=="needs_review" | warn | 引导用户去工作台核验 |
| license_reminder | 授权提醒 | license.state_changed（new≠"ok" 才发；恢复正常不弹）＋到期前 N 天预警 | warn | 到期预警按日去重（dedup_key 含日期，全天一条） |
| system_error | 系统异常 | system.error | error | 标题含 where 摘要（截断 80 字） |

task.sync.completed **故意不生成通知**——每轮同步成功都弹会刷屏，列表状态已可见。

## 5. 配置（app_settings 单键 notify_config，JSON）

默认值（DEFAULT_CONFIG，version=1）：

```json
{
  "version": 1,
  "enabled": true,
  "channels": {"in_app": true, "system_tray": true},
  "categories": {"<六分类各>": {"enabled": true, "tray": "<send_success 默认 false，其余 true>"}},
  "suppress_window_seconds": 300,
  "rate_limit_per_minute": 6,
  "license_reminder_days": 7
}
```

- 读取时 `merge_config` 与默认值合并、非法值钳制（窗口 30–86400s、限频 1–60/min、提醒天数 1–30），绝不抛异常。
- 设置界面 NotifySettingsDialog 可编辑全部字段并持久化。

## 6. 重复抑制与频率限制语义

- **抑制**：同 dedup_key 且状态为 pending/shown 的记录，在抑制窗口内再次触发 → 不新增记录，原记录 suppress_count+1。
- **限频**：每分类 60 秒窗口内新增达到 rate_limit_per_minute 后，本分类事件直接丢弃（不落库不外显）。
- **按日去重类**（授权到期预警）：suppress_any=True，dedup_key 已含日期，全天仅一条。
- **返回值口径**：check_license_reminder 以 created_count 前后比较判定"本次是否新建"，抑制合并返回旧 id 不计为新提醒（开发中修正过的缺陷，测试 test_license_reminder_same_day_suppressed 覆盖）。

## 7. 敏感内容控制

- 标题/正文只取事件负载摘要字段，再统一过 `sanitize_text`（键值形态凭据打码）；正文硬截断 MAX_BODY=200 字，标题截断 120 字。
- 完整任务内容、客户信息、API Key 一律不进入通知；专项测试用假密钥 `sk-nf001-SECRET-9876543210` 注入事件负载，断言其不出现在任何通知标题/正文（该值为测试假值，非真实凭据）。

## 8. UI 组件

- **topbar.py**：新增 🔔 按钮（objectName TopBarBell）+ 未读徽标（TopBarBellBadge，0 隐藏、>99 显示 99+）、`notification_requested` 信号、`set_unread(n)`；样式追加于 theme.py。
- **components/notify_center.py**（新建）：
  - NotificationDialog：最近 50 条列表（分类标签/级别/时间/正文/抑制计数）、刷新、全部已读、设置入口；打开即 mark_all_read。
  - NotifySettingsDialog：总开关、渠道、六分类 enabled/tray、抑制窗口、限频、提醒天数；保存走 update_config。
- **main_window.py**：装配 EventBus→NotificationService（注入 sync/scheduler 同一总线），notify_timer 3s 轮询，托盘气泡按级别映射 Critical/Warning/Information 图标。

## 9. 测试

tests/test_tp_notify_001.py **30/30 通过**（约 6.6s），覆盖：配置合并与钳制、事件→六分类映射、模拟发送强制标注、中间态静默、sync.completed 静默、恢复态不弹、抑制合并计数、限频丢弃、按日去重、脱敏（假密钥不落库）、未订阅零影响、unread/recent/mark_all_read、迁移 v8→v9、offscreen UI 冒烟（事件落库→轮询→徽标→对话框渲染→设置往返）。

回归：受影响套件（callback+api_sync+scheduler+r3+set）198/198 通过；全量 discover 973 项仅 4 项既有 UI 基线失败（与本轮改动文件不相交）。详见 docs/test_logs/test_TP-NOTIFY-001_20261224.log。

## 10. 已知限制与遗留

1. 外部 IM 渠道（企微/飞书推送）未接入——对端契约缺失，挂阻塞，未伪造。
2. 通知暂无过期清理策略（表按追加增长，suppress 控制增量；归档清理归 TP-OPS-001 运维阶段考虑）。
3. offscreen 截图为证据受限环境产物（无显示器会话下 QT_QPA_PLATFORM=offscreen 渲染），非真机桌面截图，审核时按此口径核验。
4. 全量回归 4 项既有 UI 遗留失败属 TP-UI 线历史基线，与通知功能无关。
