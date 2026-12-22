# 文件修改清单：TP-UI-001 界面框架轮（0.1.6 增量）

分支：feature/TP-016-api-sync-foundation；基线 HEAD：58219f7c5ed89ce605ed9b80816d941b1357357e
feat(ui) 提交：`3669f373409bc46499d2ac98e62781d7c2d9154b`（22 文件，+1799/−46）
test(ui) 提交：`b20e22537acf0aa04688253a4aa321e87194c067`（1 文件，+440）
文档收口提交：见远程分支最新 HEAD（docs/PR材料_TP-016.md）。

## 一、新增文件（21）

| 文件 | 说明 |
|---|---|
| taskpilot/ui/styles/__init__.py | 样式包声明 |
| taskpilot/ui/styles/theme.py | 统一主题：颜色/字体/尺寸常量、STATUS_KIND、build_qss()、apply_theme()（唯一视觉来源） |
| taskpilot/ui/components/__init__.py | 组件包声明 |
| taskpilot/ui/components/status_badge.py | STATUS_LABELS/status_label 唯一定义 + 状态标签构造 |
| taskpilot/ui/components/status_card.py | 首页数据卡片（set_value，最小宽 128） |
| taskpilot/ui/components/feedback.py | 统一提示条/空态/加载态/表格空态切换 |
| taskpilot/ui/components/sidebar.py | 左侧导航（NAV_STRUCTURE 固定结构、选中态、page_selected 信号） |
| taskpilot/ui/components/topbar.py | 顶部状态栏（五状态 chip+托盘入口+横向滚动容器） |
| taskpilot/ui/pages/__init__.py | 页面包声明 |
| taskpilot/ui/pages/dashboard_page.py | 工作台：五卡片真实统计+运行状态+最近任务（双击详情） |
| taskpilot/ui/pages/task_page.py | 任务管理：既有控件组装+时间区间筛选+TaskDetailDialog |
| taskpilot/ui/pages/schedule_page.py | 发送计划：只读列表（计划状态过滤+执行顺序） |
| taskpilot/ui/pages/group_page.py | 群配置管理：外部/本机群名分开保存+映射三态+updated_at |
| taskpilot/ui/pages/sync_page.py | 平台数据同步：Key 密码形式/掩码/可见性切换/自动同步/同步日志（模拟标注） |
| taskpilot/ui/pages/history_page.py | 发送记录：关键词+结果筛选、执行记录追溯 |
| taskpilot/ui/pages/review_page.py | 人工核验：列表+核验记录+存活守卫拒绝提示（保留既有 open_review 入口按钮） |
| taskpilot/ui/pages/node_page.py | 节点设置：单节点信息+既有安全修改入口 |
| taskpilot/ui/pages/license_page.py | 软件授权：占位（全禁用+开发测试状态标注） |
| taskpilot/ui/pages/settings_page.py | 系统设置：ui_settings 持久化/日志查看/数据库状态；开机启动/检查更新禁用+说明 |
| tests/test_ui_framework.py | 界面框架专项 30 项（test(ui) 提交） |
| docs/ui_screenshots_0.1.6/（11 张 PNG） | windows 真实平台页面截图（docs 提交） |

## 二、修改文件（3）

| 文件 | 变更 | 兼容性影响 |
|---|---|---|
| taskpilot/ui/main_window.py | 壳重构：Sidebar+TopBar+QStackedWidget 十页；STATUS_LABELS/status_label 改从组件同名导入；apply_theme 替代内联样式；新增 switch_page/apply_sync_settings/reload_ui_settings/show_task_detail/托盘方法；refresh() 接时间筛选与空态；closeEvent 前置托盘分支（默认 exit 走原流程）；resize(1280,800) | 全部既有属性/服务/信号/双 runner/定时器/关闭超时保护保留；既有对话框类未动；旧 GUI 测试零适配通过 |
| taskpilot/repository.py | 追加 dashboard_stats(today)/recent_tasks(limit)/search_send_logs(keyword,success,limit) 三只读方法 | 只增不改；每次独立短连接事务；既有方法零改动 |
| taskpilot/services/task_group_service.py | set_group_name/set_enabled 写入 config["updated_at"]（JSON 内字段） | 未动表结构与迁移默认值；旧测试仅断言既有键，兼容 |

## 三、数据库

**本轮零迁移**：沿用结构版本 v6，无新表/新列/新索引；仅 app_settings 新增运行时键 `ui_settings`（JSON，load 带默认值回退，不需要迁移脚本）。历史任务/发送日志/执行记录/核验记录/租约零删改。

## 四、删除

无文件删除；无测试删除/跳过/放宽（本轮零豁免）。