# 工作台服务接口说明 · TP-UI-003（任务书 §12 要求）

UI 需要的统计、日志、任务详情字段在 R2 服务中不存在，本任务按 §12 新增**只读查询 Service**（不复制平行业务逻辑、不改表结构）。本文列出接口签名、字段来源与对应测试。

## 一、分层与调用链

```
DashboardPage / TopBar / MainWindow
        │（只调 Service，不拼 SQL）
WorkbenchService（taskpilot/services/workbench_service.py，新增）
        │
TaskRepository 只读方法（taskpilot/repository.py，新增 5 个）
＋ ApiConfigService / NodeService（R2 既有，未改签名）
        │
SQLite（SCHEMA_VERSION=6，零迁移）
```

控制操作（暂停/继续/停止/停止全部）不在 WorkbenchService 内实现，由 `TaskService` 新增 4 个方法承接（见 §四），底层复用既有 `apply_external_status` 安全状态机。

## 二、WorkbenchService 接口签名与字段来源

| 接口 | 签名 | 字段来源 | 测试 |
|------|------|----------|------|
| 统计卡片 | `get_stats() -> dict` | `repo.workbench_stats(today)`：tasks 表聚合。today_total/today_success/today_failed/today_waiting 按 scheduled_at 前 10 位=今日；成功=simulated/completed、失败=failed、待执行=pending/retry_wait；running_total/review_total/all_total 为全库口径。空库全 0 | StatsTests（2）＋UI EmptyStateTests |
| 任务列表 | `list_tasks(keyword="", status=None, platform=None, limit=500) -> list[dict]` | `repo.workbench_tasks`：tasks 全列＋子查询最近 send_logs 的 last_result/last_success；platform 由 `platform_of_external_id()` 按去重键前缀归类（sxjob: 前缀→sxjob；无前缀→hnwb/旧记录；空→manual；未知前缀原样返回不猜值）。关键词匹配标题/外部编号/群名，LIKE 特殊字符转义 | TaskListTests（5）＋UI FilterTests（3） |
| 任务详情 | `get_task_detail(task_id) -> dict\|None` | `repo.get`＋`task_execution_summary`（send_executions 按 status 聚合：success=simulated+completed+success、failed、needs_review、inflight=authorized+sending；最近 started/finished）＋`task_content_ledger`（每条执行记录一行：seq/execution_id/attempt/status/simulated/detail/started_at/finished_at/summary/full_message）。progress={done,total,percent,note}，口径：完成=成功+失败+待核验，在途不计入 | DetailLedgerTests（服务 5＋UI 4） |
| 平台状态 | `get_platform_states() -> dict` | 每平台独立 `ApiConfigService.get_config()`（R2 双平台键 api_config/api_config_sxjob）。输出 label/state/state_label/mode/mode_label/auto_sync/last_sync_at/last_sync_error/last_sync_result；**绝不携带 api_key 原文或密文**。单平台读取异常降级为 error 状态，不影响另一平台 | PlatformStateTests（5，含 test_no_api_key_leak） |
| 系统状态 | `get_system_states() -> dict` | 六项：node（NodeService.get_node/is_active）、database（workbench_stats 试读）、sync（双平台状态汇总）、scheduler（随应用运行，注明模拟）、sender（恒 ok=False「模拟模式（真实企微发送未接入）」）、license（恒 ok=False「未接入」） | SystemStateTests（2） |
| 运行事件 | `get_events(limit=300, level=None, source=None) -> list[dict]` | `repo.runtime_events`：聚合 send_logs（send）/sync_status_logs（status）/review_logs（review）三表；级别 info/warning/error（发送失败=error、核验=warning、状态变化 reason 含失败/错误/异常升 warning）；时间统一本地 ISO（UTC CURRENT_TIMESTAMP 转换）；模拟发送文案带「模拟」前缀；不读取含密钥配置 | EventTests（6）＋UI LogPanelTests |
| 事件导出 | `export_events(path, limit=1000) -> int` | 仅导出脱敏事件文本（时间/级别/来源/任务号/文案），UTF-8；返回条数 | EventTests.test_export＋UI test_export_logs_writes_file |

## 三、Repository 新增只读方法（repository.py）

| 方法 | 行号 | 说明 |
|------|------|------|
| `platform_of_external_id(external_id) -> str`（模块级） | :14 | 去重键前缀→平台归类，零迁移方案（tasks 表无 platform 列） |
| `workbench_stats(today) -> dict` | :505 | 四卡＋扩展统计，单条 SQL 聚合 |
| `workbench_tasks(keyword, status, platform, limit) -> list[dict]` | :530 | 筛选＋平台归类＋最近发送结果子查询 |
| `task_execution_summary(task_id) -> dict\|None` | :572 | 执行记录状态聚合；任务不存在返回 None |
| `task_content_ledger(task_id) -> list[dict]` | :598 | 内容账簿（按执行记录呈现，不虚构多条内容）；附消息摘要（首行截 80 字）与全文 |
| `runtime_events(limit, level, source) -> list[dict]` | :620 | 三日志表只读聚合，时间归一化 |

**数据模型现状说明**：一个任务一条消息内容，多次执行产生多条 send_executions 记录；内容账簿按执行记录呈现（任务书 §3.5「以现有数据模型实际支持为准」），不虚构多条内容。

## 四、TaskService 新增控制方法（task_service.py:48-90）

| 方法 | 允许状态 | 目标状态 | 安全边界 |
|------|----------|----------|----------|
| `pause_task(task_id, reason)` | pending/retry_wait | paused | 其余状态抛 ValueError；sending/needs_review/终态不可打断 |
| `resume_task(task_id, reason)` | paused/stopped | pending | 同上 |
| `stop_task(task_id, reason)` | pending/retry_wait/paused | stopped | 同上 |
| `stop_all_tasks(reason) -> {"stopped":[id], "skipped":[(id,status,原因)]}` | 逐条走 stop_task 同一边界 | — | 在途/待核验/终态跳过，绝不打断在途发送 |

底层均走既有 `repo.apply_external_status(..., source="ui")`，状态变化落 sync_status_logs（运行日志可见）。测试：ControlBoundaryTests（服务 6）＋ControlBarTests（UI 4）。

## 五、与 TP-API-001-R3 并行开发的兼容声明（§12）

- 本分支基于 R2 基准 `1a16933`（分支起点 `a13a110`），**未合并、未覆盖 R3 分支任何提交**；两分支独立交付、独立审核。
- 本任务对既有 Service 的改动为**纯新增**：WorkbenchService 新文件、repository 新增只读方法、TaskService 新增 4 方法；未修改 R2 既有方法签名与行为（ApiConfigService/NodeService/SyncService/调度器均未动）。
- 唯一既有入口行为扩展：`MainWindow._set_sync_btn_enabled` 同步联动工作台「立即同步」按钮（原同步页按钮行为不变）；`_refresh_topbar` 末尾追加双平台 chips 刷新（try 包裹，异常降级不阻塞）。
- R3 若变更 Service API：本 UI 仅依赖上表所列接口，整合时按 R3 交付的《服务接口兼容说明》核对；`platform_of_external_id` 与 R3 去重键口径一致（sxjob 加前缀、hnwb/旧记录无前缀），无平行逻辑。
- 最终集成验收须在同一基线下验证统计/筛选/详情/账簿/日志/平台状态一致（§12），由项目维护者决定整合顺序。