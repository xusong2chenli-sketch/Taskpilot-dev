# 集成测试报告 — TP-INT-001（TaskPilot 0.1.9-INT1）

- 日期：2026-12-23（Asia/Shanghai）
- 分支：`feature/TP-INT-001-r3-ui003-integration`；版本 `0.1.9-INT1`；数据库 `SCHEMA_VERSION=6`（零迁移）
- 环境：Windows 10 Home 10.0.19045；Python 3.14.6（`C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\python.exe`）；PySide6；测试平台 `QT_QPA_PLATFORM=offscreen`（冒烟为 `windows`）
- 原始日志（已入库 `docs/test_logs/`）：

| 日志 | 内容 |
| --- | --- |
| `full_regression_0.1.9-INT1.log` | 全量 695 项逐条输出（1233 行） |
| `special_0.1.9-INT1.log` | 集成专项 22 项逐条输出 |
| `compileall_0.1.9-INT1.log` | compileall（`-q` 成功无输出，0 字节） |
| `smoke_0.1.9-INT1.log` | Windows 真实渲染冒烟输出（18 行） |

## 一、执行命令（裸命令，cwd＝仓库根 `D:\TaskPilot\TaskPilot_开发测试版_0.1.4`）

```bash
PY="/c/Users/小狮子/AppData/Local/Qianwen/User Data/qwen-agent/resources/runtimes/python/3.14.6/python.exe"

# 1) Windows 真实渲染冒烟（本机 mock_platform HTTP + 合成数据）
QT_QPA_PLATFORM=windows "$PY" -X utf8 "C:/Users/小狮子/AppData/Local/Temp/tp_int001_shots.py" \
  "D:/TaskPilot/TaskPilot_开发测试版_0.1.4/docs/ui_screenshots_0.1.9-INT1" \
  "D:/TaskPilot/TaskPilot_开发测试版_0.1.4" > D:/TaskPilot/smoke_tpint001.log 2>&1

# 2) 编译检查
"$PY" -m compileall -q taskpilot tests mock_platform main.py > D:/TaskPilot/compileall_tpint001.log 2>&1

# 3) 全量回归
QT_QPA_PLATFORM=offscreen "$PY" -X utf8 -m unittest discover -s tests -p "test_*.py" -v \
  > D:/TaskPilot/regression_tpint001.log 2>&1

# 4) 集成专项（单独复跑，日志为修正后版本）
QT_QPA_PLATFORM=offscreen "$PY" -X utf8 -m unittest tests.test_tp_int001 -v \
  > D:/TaskPilot/special_tpint001.log 2>&1
```

## 二、结果总览（实测）

| 套件 | 数量 | 结果 | 耗时 | 退出码 |
| --- | --- | --- | --- | --- |
| 全量回归（discover 全部 tests/test_*.py） | **695** | **OK（0 失败 0 错误 0 跳过）** | **299.667s** | 0 |
| 集成专项 `tests/test_tp_int001.py` | **22** | **OK** | 6.999s | 0 |
| compileall（taskpilot/tests/mock_platform/main.py） | — | 无输出（无错误） | — | 0 |
| Windows 真实渲染冒烟（QT_QPA_PLATFORM=windows） | 8 张截图 | **SMOKE_OK** | — | 0 |

全量日志末尾原文：

```
----------------------------------------------------------------------
Ran 695 tests in 299.667s

OK
```

### 2.1 全量模块分布（实测，从日志逐条统计）

| 模块 | 项数 | 模块 | 项数 |
| --- | --- | --- | --- |
| test_core | 27 | test_ui_framework | 30 |
| test_reliability | 37 | test_ui_integration_tp002 | 34 |
| test_stability | 17 | test_mock_platform_api | 57 |
| test_gui | 20 | test_real_api_tp001r1 | 84 |
| test_node_rule | 44 | test_real_api_tp001r2 | 92 |
| test_send_safety | 54 | test_tp001r3 | 52 |
| test_api_sync | 74 | test_workbench_tp_ui003 | 32 |
| | | test_workbench_ui_tp_ui003 | 19 |
| | | **test_tp_int001（新增）** | **22** |
| **合计** | | | **695** |

核对：R3 分支全量 622 + UI-003 分支全量 621 − 共同基准 R2 的 570 + 新增集成专项 22 = **695**，与实测一致。
旧测试 **零删除、零跳过、零放宽**；仅 2 处夹具 `TODAY` 按书面理由适配（见第五节）。

## 三、集成专项 22 项明细（`tests/test_tp_int001.py`）

| 组 | 项数 | 用例（实测均 ok） | 覆盖任务书 |
| --- | --- | --- | --- |
| IntegrationLoadTests | 3 | `test_version_is_int1`、`test_r3_modules_and_workbench_coexist`、`test_repository_both_sides_methods_coexist` | §3.3 R3 服务与 UI WorkbenchService 同时加载；版本号；repository 双方方法共存 |
| PlatformIsolationTests | 3 | `test_config_isolation`、`test_key_not_in_ui_states`、`test_key_not_in_event_export` | §3.3 双平台配置互不影响；Key 不出现在 UI/事件导出 |
| BusinessTimezoneTests | 4 | `test_get_stats_uses_business_today`、`test_business_now_fixed_offset`、`test_three_system_timezones_subprocess`、`test_migration_seed_timestamp_business_tz` | §2 P1 时区：UTC / Asia/Shanghai / America/Los_Angeles 子进程 TZ 一致；迁移种子时间戳同口径 |
| StatusMappingIntegrationTests | 6 | `test_authoritative_map`、`test_unknown_null_fail_closed`、`test_terminal_no_resurrection_via_external_status`、`test_inflight_external_sending_not_schedulable`、`test_review_no_control_entry`、`test_ui_control_allowed_sets` | §2 P1 状态映射权威表、终态防复活、在途不可调度、needs_review 无快捷重发、控制按钮启用集 |
| WorkbenchDataTests | 3 | `test_empty_stats_all_zero`、`test_platform_filter_and_detail`、`test_system_states_truthful` | §3.3 空库四卡全零；筛选/详情/账簿；系统状态如实 |
| UiIntegrationTests | 3 | `test_dashboard_beijing_label_and_clock`、`test_review_hint_no_resend`、`test_ledger_simulated_mark` | §3.3 北京时间文案与时钟；needs_review 提示不重发；模拟发送明确标注 |

所有用例使用临时 SQLite 与合成假密钥 `INT001-SYNTHETIC-KEY-DO-NOT-LEAK`，不触网、不含真实凭据。

## 四、Windows 真实渲染冒烟（QT_QPA_PLATFORM=windows）

脚本：`tp_int001_shots.py`（临时目录，仓库外运行，参数＝输出目录＋仓库根；入口先建 QApplication）。数据：本机 `mock_platform` HTTP 服务（真实 HTTP 请求，21 条虚构任务）＋合成虚构任务 `INT-DEMO-001/002`。**全部为模拟环境，不是真实平台连通证明。**

实测输出原文（`docs/test_logs/smoke_0.1.9-INT1.log`）：

```
qapplication ready
phase_empty OK: stats all zero, empty hint visible
mock platform up: http://127.0.0.1:63676
http manual sync done: 21 tasks
dual platform states: hnwb=同步异常 sxjob=已配置·待验证
test_mock_connection ok (local HTTP, wording checked)
resize smoke: 1280 -> 1024
close done hidden=True
SMOKE_OK shots=8
  ...
http-sync/detail/dual-platform/review/mock-banner/narrow/maximize/restore/resize/close: OK
```

截图清单（`docs/ui_screenshots_0.1.9-INT1/`，windows 真实渲染）：

| 截图 | 尺寸 | 对应任务书 §5 场景 |
| --- | --- | --- |
| `01_工作台_空状态.png` | 1600×1000 | 空状态（空库四卡全零＋空提示） |
| `02_工作台_任务详情.png` | 1600×1000 | 任务详情（真实 HTTP 同步 21 条后选中任务） |
| `03_工作台_双平台状态.png` | 1600×1000 | 双平台状态（hnwb/sxjob chips 独立展示） |
| `04_工作台_需人工核验.png` | 1600×1000 | 需人工核验（needs_review 提示，无快捷重发） |
| `04b_人工核验页.png` | 1600×1000 | 人工核验页（补充） |
| `05_平台数据同步_模拟模式.png` | 1600×1000 | 模拟模式（模拟平台常驻横幅、Key 掩码） |
| `06_工作台_窄窗抽屉.png` | 1125×875 | 窄窗抽屉（<1000px 自动标签页抽屉） |
| `07_最大化_工作台.png` | 1920×1001 | 最大化/还原/缩放 |

口径说明：`hnwb=同步异常` 是既有测试约定口径（`last_sync_error` 有值即标「同步异常」，见 `tests/test_workbench_tp_ui003.py:219-220`），本次合成数据含 wxid 不匹配失败条目属预期，非产品缺陷；`sxjob=已配置·待验证` 为只配置地址未做真实请求的如实状态。

## 五、夹具适配与断言修正记录（逐项书面理由）

| # | 位置 | 调整内容 | 理由（非放宽断言） |
| --- | --- | --- | --- |
| 1 | `tests/test_workbench_tp_ui003.py:26` | `TODAY = datetime.now()` → `business_now()` | P1-1 业务日期改为 Asia/Shanghai 后，夹具「今日」须与统计实现同口径；否则系统时区非北京时（如 UTC 凌晨）夹具日期与业务日期错日，造成假失败。断言意图与强度不变 |
| 2 | `tests/test_workbench_ui_tp_ui003.py:39` | `TODAY = datetime.now()` → `business_now()` | 同上（UI 套件同一夹具口径） |
| 3 | `tests/test_tp_int001.py`（新增文件编写过程中自查修正，记录备查） | `test_config_isolation`：断言另一平台保持**自身默认地址**＋空 Key＋unconfigured | `PLATFORM_DEFAULT_BASE_URLS` 中 sxjob 有默认地址；原写法误以为全空。核对 `api_config_service.py:51-52` 后按真实设计修正断言，隔离语义（互不影响、Key 不串）不变 |
| 4 | 同上 | `test_terminal_no_resurrection_via_external_status`：改为 completed/cancelled 硬终态不复活＋stopped→completed 允许＋sending/needs_review 不被覆盖 | 依权威《状态映射核对说明》§3：`stopped` 在 `allowed_from` 内属正式设计（stopped→completed 推进允许）；原断言把 stopped 当硬终态属测试预期错误，按正式文档修正 |
| 5 | 同上 | `_save_fake_key` 走真实 `save_config()` 路径 | `_save()` 不重算 `connection_state`，导致隔离测试 hnwb 仍为 unconfigured；改用真实公开入口，更贴近实际行为 |

无其他旧测试改动；未删除、未跳过、未弱化任何安全断言。

## 六、全新目录解压与启动冒烟

见打包复验结果（打包后回填于交付消息）：ZIP 文件数/字节/SHA256、解压到全新临时目录后 `python -m compileall`＋集成专项＋Windows 启动冒烟（标题含 `0.1.9-INT1`、十页切换、安全关闭）。解压复验结果：**待 #60 完成后回填**。

## 七、过程问题如实记录

1. 冒烟脚本首次运行 rc=127 静默退出：①脚本在仓库外运行缺 `mock_platform` 模块（改为参数传入仓库根）；②QWidget 在 QApplication 之前构造致 Qt 中止（入口先建 app）。均为脚本问题，非产品缺陷。
2. 冒烟断言「待核验任务控制按钮未禁用」失败：暴露**产品真实 UI 缺陷**——`_on_task_selected` 未调 `_refresh_control_bar()`；已修源码（`df57a85`），既有测试不受影响，受影响面重跑 73 项 OK。
3. 新增 `test_key_not_in_event_export` 首跑失败：暴露**真实安全缺口**——`add_send_log` 未脱敏直落库；已修源码（`ae1c129`）。
4. 冒烟中 `hnwb=同步异常` 疑云：查明为既有测试约定口径，非缺陷（见第四节说明）。

## 八、验证口径（五类标注）

| 类别 | 内容 |
| --- | --- |
| **实际运行通过** | 全量 695 项；集成专项 22 项；compileall；windows 冒烟 SMOKE_OK 8 张截图 |
| **自动化测试通过** | R3 专项 52 项、R2 专项 92 项、R1 专项 84 项、模拟平台 57 项、UI 系列 30+34+32+19 项等存量全部通过 |
| **模拟环境验证** | 冒烟同步经本机 mock_platform HTTP（真实 HTTP 请求，虚构数据）；未使用真实平台 |
| **未验证** | hnwb 真实带 Key 联调；sxjob 本次真实请求；真实企微发送；GUI 人工桌面交互；长时间稳定性 |
| **尚未实现** | 真实企微发送、授权服务器、离线 7 天授权、防时间回拨、正式 EXE、多 wxid、端到端 exactly-once |
