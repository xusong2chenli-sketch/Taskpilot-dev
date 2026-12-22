# PR 材料：TP-016 外部平台任务同步基础模块与 API 任务群配置 + TP-UI-001 正式版 UI 框架（0.1.6）

> **状态：审核草稿。未经复审不得合并。**
> 基线 0.1.5.1（feature/TP-015-send-safety）**尚未通过审核、未合并 develop**；本 PR 基于该功能分支继续增量开发，不改变其待审状态。
> **TP-UI-001 已按任务书 §10 整合进本分支同版本交付（不另起分支），最新全量 303 项 OK；界面基准见 docs/UI设计规范_TP-UI-001.md。**

## 一、分支与基线

| 项 | 值 |
|---|---|
| 功能分支 | `feature/TP-016-api-sync-foundation` |
| 创建基线 | feature/TP-015-send-safety HEAD = `9b0095487477fdea1b084e17da86203a38b9751e`（0.1.5.1） |
| 目标集成分支 | `develop`（当前 = `6a2b38f26af179822875f8852060b91d252512b2`，本轮未动） |
| main | 未动（= `6a2b38f26af179822875f8852060b91d252512b2`） |
| 历史标签 | v0.1.4 = `71055d759e89ea61a97d22a868ff18d4032214ce`，完好未动 |
| 远程 | https://github.com/xusong2chenli-sketch/Taskpilot-dev.git |

## 二、本轮新增 Commit 清单（完整 ID）

| Commit | 说明 |
|---|---|
| `6010b532c56d00a9fe7710154182bb160b0f5fc7` | feat(sync): v6迁移+外部任务标准对象+API配置服务（TP-016 §3/§4/§10） |
| `e49eed3e3a3e7e038ae8931bd587ff0ce3851466` | feat(task-group): API任务群配置服务，原始群名保留与映射预留（TP-016 §5） |
| `00b4dea1326d107045dea64c6fdfe7ae19c13cbe` | feat(sync): 同步引擎七项统计与外部状态映射框架（TP-016 §4/§6/§7/§8） |
| `a1dd425289259caa7b1398ae8afc81662585ff5c` | feat(ui): 外部平台配置/任务群对话框/自动同步与任务展示（TP-016 §3/§5/§6/§9） |
| `da48871be9b6e4db0f34344e13677de27ab51fe3` | test(sync): TP-016专项测试74项+迁移版本断言适配（TP-016 §11） |
| `58219f7c5ed89ce605ed9b80816d941b1357357e` | docs(test): 补记最终交付包校验值与复验结果（TP-016 收口末提交，TP-UI-001 基线） |
| `3669f373409bc46499d2ac98e62781d7c2d9154b` | feat(ui): 统一主窗口框架/左侧导航/顶部状态栏/十业务页面/主题与公共组件/系统托盘（TP-UI-001 §2-§8） |
| `b20e22537acf0aa04688253a4aa321e87194c067` | test(ui): 界面框架专项测试30项（TP-UI-001 §9） |
| （收口提交） | docs(ui): TP-UI-001 文档收口（设计规范/测试报告/日志/清单/截图）——完整 ID 以远程分支最新 HEAD 为准 |

不强制推送、不删除已有提交、不修改 main/develop。

## 三、变更摘要

- **数据库 v5→v6（只增不改不删）**：tasks 增 6 列（title/external_status/external_created_at/external_updated_at/synced_at/sync_error）；新表 task_external_meta（外部十字段快照+脱敏原始报文摘要，external_task_id UNIQUE）、sync_status_logs（状态变化日志）+索引；app_settings 补播 api_config/api_task_group_config 默认键（空库与升级库一致）。历史任务/发送日志/执行记录/核验记录/租约零删改；迁移幂等、失败回滚。
- **API 配置模块**（services/api_config_service.py 新建）：Base URL 校验、Key 密码形式+掩码（不进日志/异常/GUI 明文）、本地持久化重启保留、可修改可清空、Key 为空禁止真实同步、"测试连接"永远明确提示尚未配置真实接口（不伪造成功）。**加密存储未实现，仅预留 Windows 凭据方案，文档已明确标注。**
- **同步引擎**（sync_service.py 扩展）：七项统计（获取/新增/重复跳过/wxid不匹配/wxid为空/格式错误/失败）；单条失败不丢批；整批异常不清空本地任务；节点修改期间整批安全拒绝；重复导入去重；外部状态变化经映射层处理；非 detailed 模式严格兼容旧四键返回。
- **外部状态映射框架**（services/external_status_service.py 新建）：pending/paused/stopped/completed/cancelled 五态映射；paused/stopped/cancelled 仅对非 sending 任务落库（新本地状态不被调度领取）；sending 中收到停止/暂停一律转 needs_review 遵守既有发送保护；未知状态不执行（置 paused+记异常）；状态变化写 sync_status_logs（来源/时间/前后状态）。
- **API 任务群配置**（services/task_group_service.py 新建）：默认群名可配/改/启停；导入保留外部原始群名；无映射规则不与企微群名自动等同；mappings 结构预留。
- **自动同步**：默认 30 秒（5～3600）、手动立即同步、暂停/恢复、进程内互斥防重复、QThread 不阻塞主界面、关闭安全停止、失败记错误不崩溃。
- **GUI**：外部平台配置对话框、API 任务群对话框、主任务表追加显示名称（API编号_任务标题）/外部任务ID/同步时间/外部状态 4 列（前 8 列不变）、按外部 ID 查询、同步提示含七项统计。
- **单节点 wxid 规则零回退**：空/NULL/纯空格/不匹配拒绝导入，发送前再校验，五层校验链与发送安全机制（授权/租约/心跳/fencing/needs_review/存活守卫）全部原样保留。

### TP-UI-001 增补（同版本增量，零数据库迁移）
- **统一主窗口壳**：Sidebar 固定导航（工作台/任务中心/数据中心/系统管理）+ TopBar 状态栏 + QStackedWidget 十页；默认 1280×800；既有服务/信号/双 QThread runner/关闭超时保护/旧对话框全部保留（旧 GUI 测试零适配通过）。
- **统一主题与组件**：styles/theme.py 唯一视觉来源；status_badge（STATUS_LABELS 唯一定义，main_window 同名导入兼容）/status_card/feedback/sidebar/topbar。
- **工作台首页真实数据**：五卡片=repo.dashboard_stats（SQLite 实时统计）；最近任务双击详情；repository 追加 dashboard_stats/recent_tasks/search_send_logs 三只读方法（只增不改）。
- **十业务页面**：任务管理（时间区间筛选+详情）/发送计划（只读）/群配置（外部与本机群名分开保存+updated_at）/同步页（Key 掩码+可见性切换+模拟标注+同步日志）/发送记录（筛选）/人工核验（存活守卫拒绝原样，保留 open_review 入口）/节点设置/授权（占位禁用+开发测试标注）/系统设置（ui_settings 持久化+日志查看+数据库状态；开机启动/检查更新禁用+说明）。
- **托盘与窗口行为**：QSystemTrayIcon+双击恢复+右键退出走原安全关闭；close_action 默认 exit（ask/tray 可选）；托盘不可用回退最小化；app_settings 运行时键 ui_settings（默认值回退，无需迁移）。
- **数据纪律**：无虚假连接成功；Key 不进普通日志；页面切换不重复建连接/起线程（对象同一性专项断言）；未实现功能一律"未接入/模拟/开发测试状态"标注。

## 四、测试证据

- 全量（TP-UI-001 轮，最新）：**Ran 303 tests in 69.286s OK**（core27/reliability37/stability17/gui20/node_rule44/send_safety54/api_sync74/ui_framework30；0 失败/0 错误/0 跳过）。
- 全量（TP-016 轮）：Ran 273 tests in 54.958s OK；专项 74 项 OK（11.729s）。
- compileall 通过；windows 原生冒烟通过（TP-016：标题/12 列/两对话框；TP-UI-001：启动/十页切换/最大化还原/1280→1024 缩放/安全关闭 + 11 张页面截图 docs/ui_screenshots_0.1.6/）。
- 旧测试全保留；TP-016 轮唯一适配：test_send_safety 迁移版本断言改引用 SCHEMA_VERSION 并增强 v6 列断言（书面豁免见测试报告_0.1.6 第三节）；**TP-UI-001 轮零适配零豁免**。
- 五类标注与原始日志：docs/测试报告_TP-UI-001.md、docs/测试日志_TP-UI-001.md（303 项逐条全文）；历史 docs/测试报告_0.1.6.md、docs/测试日志_0.1.6.md。
- **全部同步验证为 MockTaskAdapter 模拟数据；无真实 API 请求、无真实企微发送。**

## 五、审核关注点

1. v6 迁移幂等与历史零丢失（MigrationV6Tests 5 项 + send_safety 既有用例）。
2. sending 中外部停止指令的保守处理（转 needs_review，不改库假装停止）。
3. API Key 明文存储限制（加密未实现，是否接受为阶段性状态）。
4. 旧四键兼容口径（skipped 不含 failed）是否符合集成预期。
5. 基线 0.1.5.1 未过审：本分支与 TP-015 分支的合并顺序需审核方裁定。
6. TP-UI-001：close_action 默认 exit（兼容旧测试与保守预期）；旧对话框与新页面并存（入口兼容保留，收敛前不得删除）；托盘人工交互/高 DPI 组合/长时间运行未人工验收（已如实标注）。
7. UI 长期基准 docs/UI设计规范_TP-UI-001.md：后续版本新增模块必须沿用导航结构与主题组件，请审核方确认基准文本。

## 六、明确不在本轮范围（未实现、未宣称）

真实平台 API 对接/猜测接口、真实企微发送、鼠标键盘模拟发送新增、授权服务器、离线 7 天、防时间回拨、正式 EXE、多 wxid、端到端 exactly-once。