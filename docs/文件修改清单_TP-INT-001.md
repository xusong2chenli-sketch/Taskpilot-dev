# 文件修改清单 — TP-INT-001（TaskPilot 0.1.9-INT1）

- 分支：`feature/TP-INT-001-r3-ui003-integration`
- 基线：`06c8801`（集成分支起点）；合并提交 `796e21f`（带入 R3 `e55b793` 全部改动，37 文件）
- 本清单重点记录**合并之后**集成轮自身的新增/修改（提交 `df57a85`、`ae1c129`、`2eba947`、`46ca3d2` 与本次 docs 提交）；合并带入的文件见第七节概览。

## 一、修改的文件（集成轮自身改动，8 个已跟踪文件）

| 文件 | 提交 | 改动 | 原因 / 影响 |
| --- | --- | --- | --- |
| `taskpilot/services/workbench_service.py` | `df57a85` | `get_stats()`、`get_system_states()` 的 `datetime.now()` → `business_now()`；移除 `from datetime import datetime`，新增 `from ..time_utils import business_now` | P1-1 工作台今日统计固定 Asia/Shanghai 业务日期，不随系统时区漂移；SQLite 存储格式不变 |
| `taskpilot/ui/components/topbar.py` | `df57a85` | `_tick_time()` 改 `business_now()`，文本追加「（北京时间）」 | P1-1 顶栏时钟统一业务时区 |
| `taskpilot/migrations.py` | `df57a85` | `_now_str()` 改 `business_now_str()`；移除 `datetime` 导入 | P1-1 节点配置/变更日志时间戳与 `node_service` 同口径；存储仍为 naive `%Y-%m-%dT%H:%M:%S`，schema 不变 |
| `taskpilot/ui/pages/dashboard_page.py` | `df57a85` | ① `extra_stats` 文案：`datetime.now()` → `business_now()`，「本地时间」→「北京时间」；② `_on_task_selected()` 末尾新增 `self._refresh_control_bar()` | ① P1-1 时区口径；② 修复真实 UI 缺陷：选中任务后控制栏按钮启用集停留在上一任务状态（待核验任务可能误显可用按钮） |
| `taskpilot/repository.py` | `ae1c129` | `add_send_log()` 落库前 `detail = sanitize_text(detail)` | 安全：发送日志 detail 可能回显报文/键值，凭据会经 `send_logs` 进入事件流与导出；补全 R3 §2 出口 |
| `tests/test_workbench_tp_ui003.py` | `df57a85` | `TODAY = datetime.now()` → `business_now()`；导入调整 | 夹具适配：夹具「今日」须与业务时区同口径（书面理由写入注释，非放宽断言） |
| `tests/test_workbench_ui_tp_ui003.py` | `df57a85` | 同上 | 同上 |
| `docs/交付报告_TP-API-001-R3.md` | `2eba947` | §4 摘要「1创建中→pending（标注待核验）」→「1创建中→paused（状态待核验，非永久冻结；TP-INT-001 修正…以代码 REAL_STATUS_MAP[1]='paused' 与《状态映射核对说明》为准）」 | P1-2 hnwb 状态映射文档一致性；全仓唯一矛盾处 |

## 二、新增的文件

| 文件 | 提交/状态 | 说明 |
| --- | --- | --- |
| `tests/test_tp_int001.py` | `46ca3d2` | 集成专项 22 项（6 组：IntegrationLoad 3 / PlatformIsolation 3 / BusinessTimezone 4 / StatusMappingIntegration 6 / WorkbenchData 3 / UiIntegration 3） |
| `docs/交付报告_TP-INT-001.md` | docs(int) | 本文档交付报告 |
| `docs/集成测试报告_TP-INT-001.md` | docs(int) | 裸命令＋实测结果＋模块分布＋专项明细＋冒烟＋夹具适配记录 |
| `docs/冲突处理说明_TP-INT-001.md` | docs(int) | 合并冲突逐项分析与依据 |
| `docs/文件修改清单_TP-INT-001.md` | docs(int) | 本清单 |
| `docs/已知问题与下一步建议_TP-INT-001.md` | docs(int) | 已知问题、未实现清单、下一步 |
| `docs/ui_screenshots_0.1.9-INT1/`（8 张 PNG） | docs(int) | Windows 真实渲染冒烟截图（合成虚构数据） |
| `docs/test_logs/full_regression_0.1.9-INT1.log` | docs(int) | 全量 695 项原始日志 |
| `docs/test_logs/special_0.1.9-INT1.log` | docs(int) | 集成专项 22 项原始日志 |
| `docs/test_logs/compileall_0.1.9-INT1.log` | docs(int) | compileall 日志（0 字节＝无错误） |
| `docs/test_logs/smoke_0.1.9-INT1.log` | docs(int) | windows 冒烟原始输出 |

## 三、共享服务接口集成核对记录（任务书 §2 P1-3，8 项结论：全部兼容、无需改码）

对照 `docs/服务接口兼容说明_TP-API-001-R3.md` 与 `docs/服务接口说明_TP-UI-003.md`：

| # | 核对项 | 结论 | 依据 |
| --- | --- | --- | --- |
| 1 | 群配置页群主列 vs R3 缓存剔除 `owner/owner_name` | 兼容 | `group_page.py` 群主列已显示「已脱敏」 |
| 2 | sxjob 预览字段 `job_detail_url`/`company_name`/`salary_display` vs R3 白名单 | 兼容 | 三字段均在 `SXJOB_JOB_KEEP_KEYS` 白名单（`sxjob_api_adapter.py`） |
| 3 | UI 是否引用 R3 内部函数 `_to_local_naive`/`redact_sensitive`/`strip_personal_fields` | 兼容 | 全仓 grep 无 UI 引用 |
| 4 | `TaskService` 四个控制方法边界 vs 工作台控制栏按钮启用集 | 一致 | pause:`pending/retry_wait`；resume:`paused/stopped`；stop:`pending/retry_wait/paused`；`stop_all` 跳过在途/待核验/终态（`task_service.py`、`dashboard_page._refresh_control_bar`） |
| 5 | `WorkbenchService(repo, node_service, api_configs)` 构造 vs R3 `ApiConfigService(repo, platform)` | 兼容 | `MainWindow` 按平台各建一个 `ApiConfigService`，签名未变 |
| 6 | needs_review 是否出现快捷重发 | 无 | review_hint 提示＋三按钮禁用＋`stop_all` 跳过；`test_tp_int001.py::test_review_no_control_entry`、`test_review_hint_no_resend` 覆盖 |
| 7 | 发送引擎 / 授权状态展示 | 如实 | sender/license 恒 `ok=False`，note 含「模拟/未接入」；`test_system_states_truthful` 覆盖 |
| 8 | 错误文本出口是否已脱敏 | 已脱敏 | R3 服务出口脱敏，UI 直接展示安全；本轮另补 `add_send_log` 落库脱敏 |

## 四、数据库与迁移

- **零迁移**：`SCHEMA_VERSION = 6` 未变；`tasks`、`send_logs`、`send_executions`、`review_logs`、租约表结构未动。
- 时间语义：`business_now()` 返回 Asia/Shanghai 墙上时间；naive 存储格式 `%Y-%m-%dT%H:%M:%S` 未变，历史数据零时移。
- `migrations._now_str()` 只影响新写入的节点配置/变更日志时间戳；不回填旧记录。

## 五、版本号

- `taskpilot/config.py`：`APP_VERSION = "0.1.9-INT1"`（合并时确定，见冲突处理说明）。

## 六、未改动声明

- 未改 `main`、`develop`；未改源分支 `feature/TP-API-001-R3-hardening`、`feature/TP-UI-003-workbench-redesign-r2`；未 force push；未打 Tag；`v0.1.4` 标签完好。
- 未新增/修改依赖；未改 `requirements.txt`；未改模拟平台代码。

## 七、合并带入概览（提交 `796e21f`，来自 R3 `e55b793`）

37 个文件：新增 18（`taskpilot/security_utils.py`、`taskpilot/time_utils.py`、`tests/test_tp001r3.py`、R3 文档与测试日志等），修改 19（`real_api_adapter.py`、`sxjob_api_adapter.py`、`mock_api_adapter.py`、`sync_service.py`、`api_config_service.py`、`group_mapping_service.py`、`job_info_service.py`、`node_service.py`、`review_service.py`、`scheduler.py`、`send_authorization.py`、`task_group_service.py`、`workers.py`、`config.py`、`repository.py`、`dashboard_page.py`、`group_page.py`、`tests/test_real_api_tp001r1.py`、`tests/test_real_api_tp001r2.py`）；+3612 / −177 行。详见 `git diff --stat 06c8801 796e21f`。
