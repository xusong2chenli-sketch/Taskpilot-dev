# 文件修改清单与数据库迁移说明 · TP-UI-003

分支 `feature/TP-UI-003-workbench-redesign-r2`，开发起点 `a13a110`（基准 `1a16933`）。
统计口径：`git diff a13a110 --stat`（9 个修改文件，+1095/−138）＋新增文件。

## 一、修改文件（9）

| 文件 | 变更量 | 内容 |
|------|--------|------|
| taskpilot/config.py | 2± | APP_VERSION "0.1.8-R2"→"0.1.9"（版本收口） |
| taskpilot/repository.py | +195 | 新增模块级 platform_of_external_id()＋5 个只读查询方法（workbench_stats/workbench_tasks/task_execution_summary/task_content_ledger/runtime_events）；既有方法未改 |
| taskpilot/services/task_service.py | +52 | 新增 pause_task/resume_task/stop_task/stop_all_tasks（复用 apply_external_status 安全边界）；既有方法未改 |
| taskpilot/ui/components/topbar.py | +59 | 新增 hnwb/sxjob 独立状态 chips、运行模式徽标（模拟=橙）、授权「未接入」、时间标签（1s 刷新）；refresh_platforms(states) 新方法；旧 refresh() 签名保留兼容 |
| taskpilot/ui/main_window.py | +19 | 实例化 WorkbenchService；stack setSizePolicy(Ignored,Ignored)（窄窗修复①）；_refresh_topbar 追加双平台刷新（异常降级）；_set_sync_btn_enabled 联动工作台同步按钮；导入 QSizePolicy |
| taskpilot/ui/pages/dashboard_page.py | +806 | 工作台整页重构（§11 视觉稿）：四张今日口径统计卡＋扩展统计行、左列任务列表（9 列）＋运行日志卡（级别筛选/自动滚动/导出/清空禁用）、右列执行进度卡＋内容账簿＋系统状态六项卡、底部固定控制栏、窄窗（<1000px）标签页抽屉、ExecutionDetailDialog 条目详情；主布局 SetNoConstraint＋main_split/narrow_tabs sizePolicy Ignored（窄窗修复②③） |
| taskpilot/ui/styles/theme.py | +41 | 深蓝导航常量与 QSS（SIDEBAR_DARK 等）、TopBarChipMode/Real/Ok/Err/Time 样式、统一进度条样式；字体族未改（沿用 TP-UI-001） |
| tests/test_ui_framework.py | +31 | 3 处书面豁免最小适配（四卡今日口径/run_status 承接/0.1.9 标题），断言意图不变 |
| tests/test_ui_integration_tp002.py | +28 | 4 处书面豁免最小适配（全库数移扩展行/四卡口径/夹具今日/异常注入入口），断言意图不变 |

## 二、新增文件

| 文件 | 说明 |
|------|------|
| taskpilot/services/workbench_service.py | 工作台只读服务（7 个接口，见服务接口说明） |
| tests/test_workbench_tp_ui003.py | 服务专项 32 项 |
| tests/test_workbench_ui_tp_ui003.py | UI 专项 19 项（offscreen 真实控件） |
| docs/交互验收报告_TP-UI-003.md | §6 十二场景逐项对照 |
| docs/测试报告_TP-UI-003.md | 621 项全量＋115 项专项结果、豁免清单、偶发说明 |
| docs/服务接口说明_TP-UI-003.md | §12 接口签名/字段来源/测试/兼容声明 |
| docs/文件修改清单_TP-UI-003.md | 本文 |
| docs/已知问题清单_TP-UI-003.md | 模拟/占位/待验证项与限制 |
| docs/用户操作说明_0.1.9.md | 工作台操作指南 |
| docs/交付报告_TP-UI-003.md | 交付汇总（HEAD/ZIP 校验值以交付实测为准） |
| docs/test_ui003_full_regression.log | 最终全量回归原始日志（621 OK，git add -f 入库） |
| docs/test_ui003_ui_tests.log | 专项＋UI 框架原始日志（115 OK，git add -f 入库） |
| docs/ui_screenshots_0.1.9/（15 张 PNG） | 验收截图；按 0.1.8-R3 先例**不入 Git，仅入 ZIP** |

## 三、数据库迁移说明：零迁移

- SCHEMA_VERSION 保持 **6**，未新增/修改任何表、列、索引。
- 平台来源不加列：tasks 表无 platform 列，平台编码沿用 R2 去重键前缀（sxjob 任务 external_task_id="sxjob:{id}"，hnwb/旧记录无前缀，手工任务为空），由 `platform_of_external_id()` 只读解析归类。
- 统计/账簿/日志全部是对既有表（tasks/send_executions/send_logs/sync_status_logs/review_logs/app_settings）的只读聚合查询。
- 旧版本数据库文件可直接被 0.1.9 打开，无需任何迁移动作；重启持久化一致性由截图 15 与脚本断言验证。

## 四、未触碰范围（任务书 §9）

- 未实现真实企微发送、授权服务器/一机一码/离线授权。
- 未改 hnwb/sxjob API 协议，未猜测未验证接口；真实平台连通性显示「未配置/待验证」。
- 未处理 TP-015 发送安全遗留（UI 仅防止触发：在途/待核验不可打断、无快捷重发）。
- 未合并 main/develop，未动 R3 分支与主工作目录。