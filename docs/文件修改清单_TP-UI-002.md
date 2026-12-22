# 文件修改清单：TP-UI-002（0.1.7）

基线 `1ece6a7ac2fef5e27a5dbd05b2a2e74fd06b1baa` → 本轮功能分支 `feature/TP-UI-002-service-integration`。
代码改动合计：**14 个修改文件（+591/−112）+ 1 个新增测试文件（628 行）**；另新增文档与 11 张截图。

提交对照：feat(service) `5482b6883e2004b3108543f04b2876c635c96913`（config/task_group_service/api_config_service/repository）；feat(ui) `6cad774e1c319f9e31108c2fb5f8c0cdb8b25a39`（feedback/main_window/七页面）；test(ui) `1e6570119c65034751ff23d8ce6004e85514937c`（新测试+标题断言适配）；docs(ui) 见 PR 材料。

## 修改文件（14）

| 文件 | 增/删 | 改动内容 |
|---|---|---|
| taskpilot/config.py | +1/−1 | APP_VERSION 0.1.6 → **0.1.7** |
| taskpilot/services/task_group_service.py | +110/−12 | 新增 add_mapping/update_mapping/remove_mapping（空/重复/不存在抛 ValueError）、operation_log()、_append_log（OPERATION_LOG_LIMIT=200）；set_group_name/set_enabled 写操作记录；get_config 兜底 operation_log=[] |
| taskpilot/services/api_config_service.py | +10/−1 | record_sync_result 扩展持久化九键统计（fetched/inserted/skipped/duplicate_skipped/wxid_mismatch/wxid_empty/format_error/failed/simulated），保留旧四键兼容 |
| taskpilot/repository.py | +7/−4 | search_send_logs 关键词扩展：外部编号双来源匹配（l.external_task_id OR t.external_task_id），共五 LIKE（任务ID/日志外部编号/任务外部编号/群名/详情） |
| taskpilot/ui/components/feedback.py | +32/−3 | 新增 report_error(parent,title,exc,user_message=None)：logger.exception 技术日志 + ValueError 直显/其他通用文案，QMessageBox.warning；敏感信息不进提示 |
| taskpilot/ui/main_window.py | +25/−2 | 手动同步按钮防重复（manual_sync 禁用；on_sync_done busy/正常、on_sync_error、新增 on_sync_skipped 全路径恢复）；refresh 拆 _refresh_impl 包异常统一提示；external_search placeholder"按任务标题/外部编号搜索" |
| taskpilot/ui/pages/dashboard_page.py | +11/−3 | 第六卡片"任务总数"（stats.all_total，SQLite 真实统计）；refresh 包异常统一提示 |
| taskpilot/ui/pages/task_page.py | +12/−8 | TaskDetailDialog 补"创建时间"字段；详情打开包异常提示 |
| taskpilot/ui/pages/group_page.py | +188/−39 | 映射 CRUD 编辑区（新增/修改选中/删除选中，删除二次确认默认 No）；操作记录表 5 列最近 50 条；保存/操作防重复（_acquire/_release）；保存后从库重载验证；保留旧属性兼容既有测试 |
| taskpilot/ui/pages/sync_page.py | +81/−30 | refresh_status 七项统计完整文案（获取/新增/重复/wxid不匹配/wxid为空/格式错误/失败+合计跳过）；连接状态行明示"当前为模拟数据同步…真实接口未接入"；保存/清空/测试连接包异常+防重复；手动同步忽略重复点击 |
| taskpilot/ui/pages/history_page.py | +31/−4 | 结果列按 simulated 标注"成功（模拟）/失败（模拟）"；新增"查看任务详情"按钮+双击行；refresh 包异常提示 |
| taskpilot/ui/pages/review_page.py | +44/−1 | 核验两操作期间禁用按钮防重复（finally 恢复）；新增任务详情入口；refresh 包异常提示；**服务层安全守卫零改动** |
| taskpilot/ui/pages/node_page.py | +38/−3 | 新增节点变更记录表 6 列最近 50 条倒序（node_service.change_log()）；refresh 包异常提示 |
| tests/test_ui_framework.py | +1/−1 | 窗口标题版本断言 0.1.6→0.1.7（**唯一旧测试适配，书面豁免：版本升级适配**） |

## 新增文件

| 文件 | 说明 |
|---|---|
| tests/test_ui_integration_tp002.py | 628 行，34 项集成测试（12 类，覆盖任务书 §5 十二项验收中可离屏验证的十一项；第⑫项为全量回归命令） |
| docs/测试报告_TP-UI-002.md | 命令/真实结果/失败记录/五类标注/验收对照 |
| docs/原始回归日志_TP-UI-002.log | 337 项逐条原始输出（62,098 字节） |
| docs/原始新增测试日志_TP-UI-002.log | 34 项逐条原始输出（13,191 字节） |
| docs/冒烟日志_TP-UI-002.log | windows 真实平台冒烟输出 |
| docs/新增功能说明_TP-UI-002.md | 功能清单+启动与操作说明+零迁移说明 |
| docs/已知问题与下一步建议_TP-UI-002.md | 已知问题/风险+模拟真实对照表+未实现清单 |
| docs/PR材料_TP-UI-002.md | 分支/Commit 清单/审核要点 |
| docs/ui_screenshots_0.1.7/（11 张 PNG） | 十业务页+最大化工作台，真实 windows 平台渲染 |
| docs/测试日志_TP-UI-002.md | 337 项逐条全文（.log 原件的入 Git 副本，.gitignore 排除 *.log） |
| docs/新增测试日志_TP-UI-002.md | 34 项逐条全文副本 |
| docs/冒烟日志_TP-UI-002.md | 冒烟输出全文副本 |

另修改版本文档：README.md（标题 0.1.7+TP-UI-002 改动摘要节+337 项）、CHANGELOG.md（顶部 0.1.7 节）、TASKPILOT_PROJECT_STATE.md（当前版本 0.1.7+TP-UI-002 轮节）。

## 未改动（明确保留）

- 数据库结构（SCHEMA_VERSION=6，**本轮零迁移**）、迁移框架、workers.py 后台机制、发送安全全链路（send_authorization/review_service 服务层/node_service/recovery）、调度器、同步引擎核心、既有对话框。
- 无文件删除；无测试删除/跳过/放宽（仅 1 处版本断言书面豁免）。