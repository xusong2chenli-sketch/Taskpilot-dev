# TP-ENG-001-R1：现有架构盘点报告

- 任务编号：TP-ENG-001-R1
- 盘点日期：2026-12-23
- 盘点分支：`feature/TP-UI-STD-002-ui004-redesign`
- 盘点 HEAD：`1369fedb390a1f6d68ec90bebb99b2ba02ebf427`

## 一、盘点范围

按任务书 §三「现有代码盘点」逐项检查以下模块。

## 二、逐模块盘点结果

### 2.1 SQLite 数据表和迁移

| 表名 | 用途 | 关键约束 |
|------|------|----------|
| `tasks` | 任务主表 | `external_task_id UNIQUE`；含 retry_count/next_retry_at/last_error/claimed_at/review_reason |
| `send_logs` | 发送日志 | `task_id FK`；含 attempt/execution_id/external_task_id |
| `app_settings` | KV 配置 | `key PRIMARY KEY` |
| `wx_accounts` | wxid 账号 | `wxid UNIQUE`；enabled/instance_tag |
| `send_executions` | 执行记录 | `UNIQUE(task_id, attempt)` 幂等防重 |
| `send_leases` | 发送租约 | 部分唯一索引活跃互斥；heartbeat_at/fence_token |
| `review_logs` | 核验日志 | 追加式不删除 |
| `task_external_meta` | 外部任务快照 | `external_task_id UNIQUE` |
| `sync_status_logs` | 外部状态变化日志 | 追加式不删除 |

**迁移版本**：SCHEMA_VERSION=6，v1→v6 链式迁移完整。

### 2.2 任务模型与状态枚举

**文件**：`taskpilot/models.py`（90 行）

| 状态值 | 含义 | 终态 | 任务书对应 |
|--------|------|------|-----------|
| `pending` | 待执行 | 否 | ✅ 待执行 |
| `sending` | 执行中（已认领） | 否 | ✅ 执行中 |
| `retry_wait` | 等待重试 | 否 | — |
| `simulated` | 模拟成功 | ✅ | ✅ 模拟成功 |
| `failed` | 确认失败 | ✅ | ✅ 执行失败 |
| `needs_review` | 结果不确定 | ✅ | — |

**缺失状态**（任务书 §四-C 要求）：
- `cancelled`（已取消）— 未实现
- `intercepted`（已拦截）— 未实现（当前拦截直接置 failed）

### 2.3 调度服务

**文件**：`taskpilot/services/scheduler.py`（232 行）

核心流程 `run_due()`：
1. 门控检查（节点未配置→跳过）
2. 崩溃恢复 `recover_stale()`
3. 候选扫描：`due_tasks()` + `retry_ready_tasks()`
4. 原子认领 `claim_task()`
5. wxid 校验 `node.validate_task_wxid()`
6. 账号匹配 `accounts.match_for_task()`
7. 发送授权 `auth.authorize()`
8. 模拟发送 `GuardedSender(MockWeComSender)`
9. 终态事务（状态+日志+执行记录+租约同一事务）

**对应任务书**：§四-A ✅ 完整

### 2.4 发送引擎

**文件**：`taskpilot/services/sender.py`（63 行）

| 类 | 功能 | 状态 |
|----|------|------|
| `IdempotentSenderAdapter` (ABC) | 幂等发送接口 | ✅ 接口已定义 |
| `MockWeComSender` | 模拟发送器 | ✅ `simulated=True`，detail 含"未实际发送" |
| `GuardedSender` | 装饰器，发送前二次 wxid 校验 | ✅ |

**对应任务书**：§四-B ✅ 模拟实现，真实适配器接口预留

### 2.5 工作线程

**文件**：`taskpilot/workers.py`（192 行）

| 类 | 功能 |
|----|------|
| `SchedulerWorker` | 调度常驻线程 |
| `SyncWorker` | 同步常驻线程 |
| `PlatformQueryWorker` | 平台查询线程 |
| `BackgroundRunner` | 统一管理启停 |

双重防重入（worker `_busy` + scheduler `_running`）；安全停止不使用 terminate。

**对应任务书**：§四-A ✅ 后台驱动

### 2.6 发送授权

**文件**：`taskpilot/services/send_authorization.py`（324 行）

| 功能 | 状态 |
|------|------|
| 节点修改锁检查 | ✅ |
| wxid 精确匹配 | ✅ |
| 幂等键生成 `external_task_id#attempt` | ✅ |
| 执行记录 INSERT（UNIQUE 防重） | ✅ |
| fencing 隔离令牌 | ✅ |
| 心跳续租（daemon 线程） | ✅ |
| 租约接管与令牌轮换 | ✅ |

**对应任务书**：§四-A/F ✅

### 2.7 人工核验

**文件**：`taskpilot/services/review_service.py`（181 行）

| 方法 | 功能 |
|------|------|
| `confirm_sent(task_id, reason)` | needs_review → simulated |
| `confirm_not_sent(task_id, reason)` | needs_review → pending（重新入队） |

原因必填；条件 UPDATE 防并发；执行者存活检查。

**对应任务书**：§四-E ✅

### 2.8 安全存储

**文件**：`taskpilot/services/security_store.py`（111 行）

Windows DPAPI `CryptProtectData`/`CryptUnprotectData`；fail closed；旧明文兼容读取。

### 2.9 数据访问层

**文件**：`taskpilot/repository.py`（682 行）

关键方法：`create()`（原子去重）、`claim_task()`（原子认领）、`finalize_task()`（终态事务）、`recover_stale_task()`（崩溃恢复）、`due_tasks()`、`retry_ready_tasks()`。

### 2.10 UI 层调度状态调用

UI 通过 `SchedulerWorker` 的信号机制获取调度状态更新。调度结果经 Signal 回传 GUI 线程，异常文本统一 `sanitize_text` 脱敏。

## 三、测试覆盖情况

| 测试文件 | 行数 | 覆盖范围 |
|----------|------|----------|
| `tests/test_core.py` | 249 | CRUD、迁移、时间约定、调度幂等 |
| `tests/test_reliability.py` | 611 | 原子认领、状态机、重试、崩溃恢复、并发同步 |
| `tests/test_send_safety.py` | 1032+ | 发送授权幂等、节点修改并发、心跳fencing、人工核验闭环 |

### 任务书 §五 测试要求覆盖对照

| 测试场景 | 覆盖状态 |
|----------|----------|
| 正常任务进入队列 | ✅ |
| 未到计划时间不执行 | ✅ |
| 已成功任务不重复执行 | ✅ |
| 空 wxid 拦截 | ✅ |
| NULL wxid 拦截 | ✅ |
| **纯空格 wxid 拦截** | ⚠️ 需确认 |
| 不匹配 wxid 拦截 | ✅ |
| 完全匹配 wxid 允许执行 | ✅ |
| 无群配置任务拦截 | ✅ (MockWeComSender 空群名→retryable=False) |
| 模拟发送成功 | ✅ |
| 模拟发送失败 | ✅ |
| 重试次数限制 | ✅ |
| 重复入队防护 | ✅ |
| 并发执行安全 | ✅ |
| 暂停与恢复 | ⚠️ 需确认（调度器无显式暂停接口） |
| 程序异常退出后恢复 | ✅ (recover_stale) |
| SQLite 写入异常 | ⚠️ 需确认 |
| 执行记录持久化 | ✅ |
| 模拟成功≠真实成功 | ✅ (SendResult.simulated=True) |
| 不确定结果防重复发送 | ✅ (needs_review + 执行者存活检查) |

## 四、任务书 §四 A~G 对应总结

| 条款 | 模块 | 状态 | 差距 |
|------|------|------|------|
| A. 任务调度 | scheduler + workers + repository | ✅ 完整 | 缺显式暂停/恢复接口 |
| B. 执行前校验 | scheduler + send_authorization + GuardedSender | ✅ 完整 | — |
| C. 任务队列 | SQLite 状态字段 | ⚠️ 基本完整 | 缺 cancelled/intercepted 状态 |
| D. 模拟发送执行器 | MockWeComSender + GuardedSender | ✅ 完整 | 真实适配器接口已预留 |
| E. 失败重试与异常恢复 | scheduler + send_authorization | ✅ 完整 | — |
| F. SQLite 持久化 | database + migrations + repository | ✅ 完整 | — |
| G. 日志与运行状态 | workers 信号 + sanitize_text | ⚠️ 基本完整 | 缺独立运行状态查询接口 |

## 五、可复用模块清单

以下模块已实现且可复用，R1 不需要重新实现：

1. `taskpilot/database.py` — 数据库连接和事务管理
2. `taskpilot/migrations.py` — 6 级版本迁移链
3. `taskpilot/repository.py` — 完整数据访问层
4. `taskpilot/models.py` — 任务模型和状态枚举
5. `taskpilot/services/scheduler.py` — 调度引擎核心
6. `taskpilot/services/sender.py` — 模拟发送器
7. `taskpilot/services/send_authorization.py` — 发送授权和幂等保护
8. `taskpilot/services/review_service.py` — 人工核验
9. `taskpilot/services/security_store.py` — DPAPI 安全存储
10. `taskpilot/workers.py` — 后台线程管理

## 六、需要增量开发的内容

| # | 内容 | 优先级 | 说明 |
|---|------|--------|------|
| 1 | 补充 cancelled/intercepted 状态 | P2 | 需要数据库迁移 v7 |
| 2 | 调度器显式暂停/恢复接口 | P2 | 当前通过 worker stop 实现 |
| 3 | 独立运行状态查询接口 | P3 | 供 UI 展示调度引擎运行指标 |
| 4 | 纯空格 wxid 拦截测试用例 | P1 | 需确认现有测试是否覆盖 |
| 5 | SQLite 写入异常测试 | P2 | 需补充 |

---

*报告生成时间：2026-12-23*
*盘点人：千问Go！*
