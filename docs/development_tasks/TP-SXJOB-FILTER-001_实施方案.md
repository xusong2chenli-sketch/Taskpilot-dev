# TP-SXJOB-FILTER-001 技术实施方案（待项目负责人批准）

日期：2026-12-25 ｜ 分支：feature/TP-UI-STD-002-ui004-redesign
依据：远程 e084a43 版任务书（含 §6.1 四阶段强制原则）

## 0. 基线核实与冲突报告（编码前必读）

| 项 | 值 |
|---|---|
| 远程 HEAD | `e084a43e67f6dd3efaf20d51008e37de225e409c`（新增 2 个 docs 提交：任务书定义+四阶段补充） |
| 本地 HEAD | `732d8cee452fab1439239f2cb62bb9f7c52105ca`（含 c4c0eab，2 个本地提交未推送） |
| 工作区 | 15 个已跟踪文件未提交改动（sxjob 修复、UI 布局、logo 等）+ 未跟踪产物 |
| PROJECT_STATUS.md | 仍记录旧 HEAD 6f7f8be（任务书 §5 已知悉，本任务交付时一并更新） |

**须报告事项（不自行取舍）**：
1. **H-014 未通过**：ChatGPT 总验收"暂不通过"，0.2.1 禁正式发布，整改项 H014-01~07 未闭环。本任务为纯只读筛选功能，不触碰整改对象代码（备份恢复/调度暂停/真实 Sender），符合任务书边界；但按规范如实报告该状态。
2. **H014-03 全绿基线冲突**：当前回归基线存在 4 项既有 UI 断言失败（test_system_states_truthful、test_sidebar_width_210、test_status_card_supports_icon_text、test_dashboard_has_four_stat_cards_with_icons）。本任务不修改这 4 项涉及文件，L2 回归以"无新增失败"为口径，全绿留待 H014-03 整改。
3. **sxjob 修复未入库**：新功能依赖工作区内未提交的 `_normalize_base_url` 防呆（H-015）。因用户指令 git 暂停，本任务在工作区状态上继续开发；建议批准方案时一并决定是否先将 sxjob 修复提交为前置 commit。
4. **远程 2 个 docs 提交未合并到本地分支**：任务书内容已按远程最新版获取；git 恢复后 rebase 即可，无代码冲突（纯新增文档）。

## 1. 范围裁定（严格按任务书 §104）

**本任务交付**：筛选配置弹窗（UI）+ 测试拉取（真实只读 GET，零副作用）+ 筛选条件保存（`app_settings` 键 `sxjob_filter_config`，保存≠导入）。
**本任务不实现**：职位导入、群分配、真实发送（仅在方案中给出后续任务拆分建议）；但架构上保证测试拉取结果只存在于内存，与正式任务库物理隔离，为环节二预留清晰边界。

## 2. UI 设计（遵循 UI-STD-002 v2.0）

- **入口**：平台同步页 sxjob 卡片新增「职位筛选与测试拉取」按钮（secondary 样式），打开模态弹窗 `JobFilterDialog`（约 1080×720，可缩放，最小 900×600）。不新增侧栏一级项，避免破坏现有导航结构。
- **布局**：左侧 QScrollArea 条件表单（分组卡片：检索词｜职位条件｜时间范围｜企业去重与数量），右侧结果区（QGridLayout 两列卡片规范、末行 setRowStretch），底部按钮栏（测试拉取 primary / 保存筛选条件 secondary / 确定 secondary / 取消 secondary）。
- **表单控件**（每项标注服务端/本地/不支持，见 §3 映射表）：
  - 检索词：QLineEdit，≤15 项逗号分隔，去空去重，占位提示"匹配职位名称或企业名（本地精确过滤）"；附「平台宽匹配预筛」复选框（默认关，开启才传服务端 keyword，tooltip 说明平台语义含详情/标签/福利）。
  - 分类/区域/学历/经验：ID 输入框（QSpinBox/QLineEdit），标注"平台未提供字典接口，请填写 sxjob 数字 ID"——**不伪造中文下拉**。
  - 审核状态：下拉 全部/0 待审核/1 已通过（任务书 §2 已给语义）。
  - 薪资下限/上限：整数输入（元/月口径，面议不换算，UI 注明"面议职位不受薪资条件影响"→ 实际按平台字段缺失=不命中处理并在报告注明）。
  - 发布时间范围：两个 QDateEdit（created_start/created_end，服务端参数，注明时区口径以平台返回为准）。
  - 工作类型/福利/浏览量/投递量/招聘状态：**本地筛选区**，控件旁徽标"本地筛选"；expired_status_code 语义未核实→本任务禁用并 tooltip 说明。
  - 推送状态/推送时间/群推送时间：**不放入本弹窗**（属 TaskPilot 本地状态，与测试拉取无关），hint 条一行说明。
  - 企业黑名单：复选（默认关）+ 关键词输入；开启时结果行标注被剔除数（审计）。
  - 数量上限：默认 500，可 1~2000；分页遵守现有 limit=20/MAX_PAGES/节流重试。
- **右侧结果区**：顶部统计行（命中总数/去重后/实际选取/截断提示/页数/耗时/来源=真实 sxjob 只读/测试时间/条件摘要 hash 前 8 位）+ QTableWidget（企业名/职位名/薪资/地址/发布时间/审核状态/详情链接列，缺 job_detail_url 显示"缺失"，不按 ID 拼接）+ 状态机：空态引导→拉取进度（第 x 页/已命中 y）→成功列表/无结果/鉴权失败/分页失败（失败不留半成品，可重试）。
- **脱敏**：界面与日志均不含 API Key；结果表不含联系人/手机号/邮箱字段（白名单裁剪后本就不含）。

## 3. API 参数映射（服务端/本地/不支持三分类）

| 筛选项 | 通道 | 依据 |
|---|---|---|
| limit/offset/order(-id) | 服务端·已实测 | probe_report + evidence JSON |
| keyword | 服务端·OpenAPI 声明（未实测） | 任务书 §2；首用真实取证，422/被忽略则回落本地并标注 |
| company_id/subarea_id/category_id/is_validated/salary_low/salary_high/edu/region/work_years/created_start/created_end | 服务端·OpenAPI 声明（未实测） | 同上；逐个容错 |
| 企业关键词、title 精确匹配、work_type、welfare、views、applies、去重、黑名单、数量上限 | 本地 | OpenAPI 未声明对应 query，禁止发送未文档化参数 |
| expired_status_code 筛选 | 暂不支持（禁用） | 仅有返回字段证据，语义未核实 |
| 字典下拉 | 不提供 | 无字典接口证据 |

服务端参数经新常量 `SXJOB_QUERY_WHITELIST` 白名单过滤后才可拼入 query；Key 仅走 Header。

## 4. 服务层设计（复用优先，不造轮子）

- 新增 `taskpilot/services/job_filter_service.py`：`JobFilterService(client: SxjobReadonlyClient, cfg: dict)`
  - `test_pull(progress_cb, cancel_cb) -> FilterResult`：分页循环调 `client.job_list()`（复用现有节流/重试/Retry-After/页数保护），逐页经 `SXJOB_JOB_KEEP_KEYS` 白名单裁剪 → 服务端参数已过滤后**本地二次过滤**（关键词 OR、企业关键词、work_type 等）→ 企业去重（company_id 优先，company_name 规范化兜底）→ 截断至上限并记录截断数。
  - 全程**只读**：不 import SyncService、不触碰 tasks 表、不写 `incremental_cursor`、不发 EventBus 发送类事件、不 import 任何 sender/notify 发送路径。结果仅存内存对象 + 最近一次摘要（`app_settings.sxjob_filter_last_summary` 可选，若写入则仅统计数字不含职位明细，避免变相入库）。
  - 取消：cancel_cb 页间检查，中断即返回"已取消"部分统计，不伪装成功。
- 适配器最小扩展：`SxjobReadonlyClient.job_list()` 增加可选 kwargs 透传白名单参数（默认不传=现行为不变，hnwb 零影响）；`SXJOB_JOB_KEEP_KEYS` 增补已证实响应字段（company_id/company_name/work_type/views/applies/welfare/updated_at/republish_at/salary_low/salary_high）——数据最小化审查：均为招聘公开信息字段，无个人标识。
- 配置持久化：`app_settings` 单键 `sxjob_filter_config`（JSON，沿用 notify_config 惯例），`_seed_setting_if_absent` 补播；读写走既有 repository settings 接口，无 schema 迁移（SCHEMA_VERSION 保持 9）。

## 5. 测试计划

- **L1 新增** `tests/test_tp_sxjob_filter_001.py`（复用 `_SxStubHandler` 桩，子类扩展解析服务端参数并支持"参数被忽略"故障注入）：
  参数白名单（非白名单 key 绝不进 query）、关键词 15 项/中文/空格/去重/空、AND/OR 组合、服务端+本地双层过滤、企业去重两路径、上限截断与提示、字典缺失输入 ID 校验、非法薪资/日期、取消/422 鉴权/429/分页中断零副作用断言（tasks 表行数与 app_settings 游标不变）、保存配置≠导入。
- **L2 直接影响回归**：test_tp001r3 + test_real_api_tp001r2（sxjob 连接/手动同步/分页保护/脱敏）、hnwb 隔离套件、test_send_safety（守卫未动）、设置持久化。口径：无新增失败（4 项既有基线失败如实记录）。
- **真实取证**：真实只读 GET 逐个验证 §3 服务端参数（每参数一次 limit=1 探测 + 一次组合拉取），结果写入报告；全程无写请求。
- **GUI 截图**：真实程序渲染（MainWindow 实例化 + 弹窗），覆盖空态/加载/成功/无结果/鉴权失败/分页失败/截断 7 态，脱敏。口径说明：本会话无显示器环境，采用 offscreen 平台渲染真实代码截图（与 H-015 同口径），非设计稿；如需真机桌面截图请在 GUI 打开后截屏替换。
- 日志：`docs/test_logs/test_TP-SXJOB-FILTER-001_20261225.log`（含时间戳+Git HEAD，提交前脱敏）。

## 6. 风险与对策

| 风险 | 对策 |
|---|---|
| OpenAPI 声明参数实际被忽略/报错（未实测） | 首用真实取证；报错→自动回落本地筛选并在 UI 标注"该条件为本地筛选"；被忽略→结果统计提示 |
| created_start/end 时区口径未确认 | 只传日期字符串，报告注明实测边界，不做本地二次时间推断 |
| 500 条=25 页拉取耗时 | 进度显示+取消按钮；沿用节流，不并发 |
| 薪资口径（面议/非月薪）误滤 | 缺失 salary 字段职位默认不命中并在 UI 说明；不换算 |
| 与 H-014 整改线交叉 | 不改 sender/scheduler/授权/备份文件；交叉文件清单在交接中列明 |

## 7. 交付物清单（完成后停止，等 ChatGPT 独立复审）

代码+实现说明（docs/development_tasks/TP-SXJOB-FILTER-001_实现说明.md）+ 测试日志 + 7 态截图 + 修改文件清单 + 完整 40 位 SHA（git 恢复后）+ 已知问题 + PROJECT_STATUS/ITERATION_LOG 更新 + 交接 **H-016**（qwen_to_chatgpt，不覆盖历史）。

**后续任务建议（不在本任务编码）**：TP-SXJOB-IMPORT-001 导入确认流（预计导入/重复/更新/跳过预览+幂等 upsert+默认 paused）；TP-SXJOB-GROUP-001 群分配（稳定群标识+歧义 fail closed）；TP-WXREAL-SEND-001 真实发送（独立安全评审）。

## 8. 修改文件预估

新增：`taskpilot/services/job_filter_service.py`、`taskpilot/ui/dialogs/job_filter_dialog.py`（或 pages 下，视 dialogs 目录现状）、`tests/test_tp_sxjob_filter_001.py`、文档/日志/截图。
修改：`taskpilot/adapters/sxjob_api_adapter.py`（job_list kwargs 白名单透传+KEEP_KEYS 增补）、`taskpilot/ui/pages/sync_page.py`（入口按钮）、`taskpilot/migrations.py`（补播配置键，空库路径）、`taskpilot/ui/main_window.py`（装配 service，只读通道复用 submit_platform_query）。
**不触碰**：sender/scheduler/review/授权/wxid 守卫/H-014 整改对象、hnwb 适配器。
