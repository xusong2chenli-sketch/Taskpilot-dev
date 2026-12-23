# TaskPilot 开发测试版 0.1.9-INT1

> **0.1.9-INT1（TP-INT-001 集成候选版，2026-12-23）**：在集成分支 `feature/TP-INT-001-r3-ui003-integration` 上将 **TP-API-001-R3**（`e55b793`）合入 **TP-UI-003 工作台重构 0.1.9**（`cb04d97`），merge commit `796e21f`（保留双历史，2 处冲突逐项解决）。修复 P1-1 工作台/顶栏/节点时间戳统一北京时间（`business_now()`，SQLite naive 存储格式与 v6 零迁移不变）；P1-2 修正 R3 交付报告「1创建中→pending」文档矛盾为 `paused`（以代码 `REAL_STATUS_MAP` 为准）；P1-3 共享服务接口 8 项核对全部兼容。另修复两处实测暴露的真实缺陷：`add_send_log` 落库前脱敏（Key 曾可经事件流导出）、工作台选中任务后即时刷新控制栏按钮。全量 **695 项 OK（299.667s）**＝R3 622＋UI 621−R2 570＋集成专项 22；compileall 通过；windows 真实渲染冒烟 SMOKE_OK 8 张截图（`docs/ui_screenshots_0.1.9-INT1/`，合成数据）。**未合并 main/develop、未改源分支，待独立审核；hnwb 真实带 Key 联调未做（旧 Key 已暴露禁用）。** 详见 `docs/交付报告_TP-INT-001.md`。

TaskPilot 是 Windows 桌面企业微信任务发送工具的开发测试版。本版本在 0.1.7（TP-UI-002）基础上进行 **TP-API-001：外部平台模拟 API 系统与真实接口适配架构**——新增可独立运行的本地模拟平台 HTTP 服务（`mock_platform/`，仅标准库：API Key 鉴权/分页/增量/任务 CRUD 与状态操作/健康检查/11 种故障注入），TaskPilot 经 **HttpMockApiAdapter 真实 HTTP 请求**完成任务获取、增量同步（游标持久化、成功才推进）、任务变更检测（updated 统计、sending/终态保护）、状态同步与异常处理；同步页新增 API 模式切换（真实模式禁用）与模拟平台常驻横幅；RealApiAdapter 占位待 openapi.json。**本轮零数据库迁移（沿用 v6，api_mode/incremental_cursor 存 api_config JSON）**；单节点 wxid 规则与发送安全机制**零回退**。**hnwb.net OpenAPI 文档实测不可获取（招聘门户首页兜底），未猜测任何真实接口；全部同步验证为本地模拟平台（真实 HTTP 通信），不是真实业务平台；企业微信发送仍为模拟功能，界面全部明确标注。**

> 本版本为开发测试版。基线 0.1.7（TP-UI-002）**尚未通过审核、未合并 develop**，本版本基于该功能分支创建 `feature/TP-API-001-mock-platform-api` 继续开发。全量 **394 项测试通过**（337 基线 + TP-API-001 真实 HTTP 专项 57 项）。**待审核，不认定为正式通过版本，不得提前合并**。
> **TP-UI-001（同版本增量）**：统一主窗口框架（左侧导航+顶部状态栏+十业务页面+系统托盘+统一主题），首页统计来自真实 SQLite，未实现功能明确标注"未接入/模拟/开发测试状态"。界面基准见 `docs/UI设计规范_TP-UI-001.md`，后续版本必须沿用。
> **0.1.8-R1 起 API Key 采用 Windows DPAPI（当前用户范围）加密保存**；DPAPI 不可用时回退明文并以 key_encrypted=False 明示风险，界面同步提示。请勿在共用电脑填写真实密钥。
> **TP-API-001-R1（同分支增量）**：真实 hnwb.net 只读 API 适配（X-Api-Key 头/仅 GET/五接口）＋职位信息获取/详情链接/消息生成＋外部群 chat_id 人工映射。全量 **478 项测试通过**（337 基线＋57 模拟专项＋84 R1 专项，全部本地桩验证）。**真实平台带 Key 调用未完成（OpenAPI JSON＋只读 Key 待用户提供），相关验收项如实标注未闭环，未用桩结果冒充真实验证。**
> 最终原则：先把同步链路建设正确，再接入真实平台；宁可让不确定的任务等待人工核验，也不为了自动化而冒险重复发送企业微信消息。

## 环境
- Windows 10/11
- Python 3.11 或更高版本（本轮测试实际执行环境为 Python 3.14.6）
- PySide6_Essentials 6.12.1 + shiboken6 6.12.1（已安装并完成 GUI 自动化测试）

## 安装与启动
```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python main.py
```

首次启动若未配置节点 wxid，会弹出提示引导配置；**配置完成前不执行任何任务**。

若暂时不安装 PySide6，可运行核心测试（GUI 测试自动跳过）：
```powershell
python -m unittest discover -s tests -v
```

## 0.1.5 改动摘要（对应任务书 P0/P1）
1. **统一发送授权**（P0）：authorize 单事务发放执行记录+租约（节点 wxid+version 快照）；发送完成释放；异常/崩溃有安全恢复。节点修改必须等待在途发送安全完成或转核验，**不能绕过发送保护**；修改期间禁止新发送。
2. **needs_review 防重复发送**（P0）：认领超时恢复、发送器异常、节点修改等待超时一律转 needs_review；不被调度自动领取；人工确认已发送→记录成功不再重发，确认未发送→重新入队（保留重试计数）；核验操作记录时间/结果/原因。
3. **幂等保护基础**（P0）：external_task_id 唯一标识；send_executions UNIQUE(task_id,attempt)+在途互斥索引；幂等键 external_task_id#attempt；日志可追溯任务/外部 ID/执行次数/结果；状态与记录同事务。IdempotentSenderAdapter 为真实适配器预留幂等接口（**仅设计，端到端 exactly-once 未实现**）。
4. **节点修改安全**（P0）：修改锁+条件 UPDATE（version+1）+不匹配未完成任务清扫 failed；不删除历史任务与日志；旧节点任务不会在新节点下执行。
5. **人工核验界面**（P1）：主窗口"待核验任务"→8 列表格+确认已发送/确认未发送并重新入队/查看执行日志；全部二次确认（默认 No）+原因必填+写核验日志。
6. **回归测试**（P1）：旧 145 项全保留（4 处断言按书面豁免改写），新增 37 项专项，首轮共 182 项全部通过；**复审修复轮新增 10 项后全量 192 项全部通过**；完整原始日志见 docs/测试日志_0.1.5.md。
7. **复审修复轮**（第五次审核三个 P0）：①执行序号 authorize 事务内 MAX(attempt)+1 独立分配，核验重入队不再撞唯一约束；②租约心跳（5 秒 daemon 续租）+ 接管前执行者存活确认（存活不接管）+ fence 隔离令牌轮换（旧执行者心跳/终态/释放全部失效），v4→v5 迁移只增列；③节点修改期间已认领未授权任务安全恢复 pending（不计失败），修改完成后正常调度。
8. **0.1.5.1（TP-015-FIX01）保守执行保护补强**：①人工核验存活守卫——执行者仍存活（心跳新鲜）时 confirm_sent/confirm_not_sent 一律拒绝，核验兜底只释放失联租约；②废除 force 强制接管——任何路径只接管已失联执行者；节点修改延长等待后仍有存活执行者时**安全取消本次修改**（配置不变、锁释放、明确提示），绝不把等待超时当作发送停止；③补强验证——并发授权序号互不相同、多轮核验 retry_count 不变、修改锁拒绝零无效执行记录、多线程同时修改节点与调度等新增 7 项测试，全量 **199 项 OK**。本轮无数据库结构变更（沿用 v5）。详见 docs/修复说明_0.1.5.1.md、docs/测试报告_0.1.5.1.md。

## 0.1.6 改动摘要（TP-016，对应任务书 P0/P1）
1. **外部 API 配置模块**（P0）：主界面"外部平台配置"对话框——API 地址（格式校验）、API Key（密码形式显示，日志/异常/界面一律掩码 `****（已配置，长度 n）`）、保存/清空、测试连接（**明确提示尚未配置真实接口，不伪造成功**）、启用/暂停自动同步、同步间隔、最近同步时间/结果/错误。配置存 app_settings 键 `api_config`，重启保留。**加密存储未实现（明文保存），Windows 凭据方案仅预留。**
2. **同步架构**（P0）：适配器与本地库分离、请求与转换分离；单条转换失败不丢整批；整批异常不清空本地任务；同一外部任务去重；七项统计（获取/新增/重复跳过/wxid不匹配/wxid为空/格式错误/失败）；ExternalTask 十字段标准对象（external_task_id/title/wxid/group_name/message/scheduled_at/status/source/created_at/updated_at），真实字段映射待 API 文档，不猜测。
3. **API 任务群配置**（P0）：默认群名可配置/修改/启用停用；导入保留外部原始群名；**无映射规则时外部群名与企微群名不自动等同**；mappings 结构预留。配置键 `api_task_group_config`。
4. **自动同步**（P0）：默认 30 秒（5～3600 可改）、手动立即同步、暂停/恢复、同一时间禁止重复同步（互斥）、QThread 不阻塞主界面、关闭安全停止、失败记错误不崩溃不清空任务。**全部由 MockTaskAdapter 模拟数据验证。**
5. **外部状态映射框架**（P1）：pending/paused/stopped/completed/cancelled 映射层；paused/stopped/cancelled 后不再启动新发送（新本地状态不被调度领取）；**sending 中收到停止/暂停一律转 needs_review，遵守既有发送保护，不改库假装停止**；未知状态不执行并记异常；状态变化写 sync_status_logs（来源/时间/前后状态）。
6. **单节点 wxid 规则完整保留**（P0）：空/NULL/纯空格/不匹配拒绝导入；仅精确匹配进可执行队列；发送前再校验；节点修改期间同步整批安全拒绝。
7. **任务展示**（P1）：显示名"API编号_任务标题"（如 API20261222001_每日业务通知）；保留外部 ID 与原始标题；按外部 ID 查询；主表追加显示名称/外部任务ID/同步时间/外部状态 4 列（前 8 列不变）。
8. **数据库 v6**：tasks 增 6 列 + task_external_meta（十字段快照+脱敏原始报文摘要）+ sync_status_logs 两新表；只增不改不删，幂等可重跑，失败回滚，历史零丢失。
9. **测试**：旧 199 项全保留（1 处迁移版本断言按书面豁免适配并增强），新增 tests/test_api_sync.py 74 项专项；全量 **273 项 OK**。详见 docs/测试报告_0.1.6.md、docs/测试日志_0.1.6.md。

## TP-UI-001 改动摘要（正式版 UI 框架，0.1.6 同版本增量）
1. **统一主窗口壳**：左侧导航（工作台/任务中心/数据中心/系统管理，固定结构）+ 顶部状态栏 + QStackedWidget 十页；默认 1280×800，支持最大化/最小化/缩放（1280→1024 实测）；既有服务/信号/双后台线程/关闭超时保护全部保留。
2. **工作台首页**：五数据卡片（今日任务/成功/等待/失败/待核验）**全部来自 SQLite 真实统计**（repo.dashboard_stats）；运行状态区；最近任务列表双击查看详情。
3. **十业务页面**：任务管理（新增时间区间筛选+详情）、发送计划（只读）、群配置管理（外部/本机群名分开保存+修改时间）、平台数据同步（Key 掩码/可见性切换/模拟同步标注/同步日志）、发送记录（关键词+结果筛选）、人工核验（存活守卫拒绝路径原样）、节点设置、软件授权（占位禁用+开发测试标注）、系统设置（窗口行为持久化/日志查看/数据库状态；开机启动与检查更新禁用+说明）。
4. **统一主题与公共组件**：styles/theme.py 唯一视觉来源（蓝色主色/浅色商务/统一按钮高度 32/输入框 30/表格行高 30/圆角 6）；status_badge/status_card/feedback/sidebar/topbar 组件；十页统一空态/错误提示/操作反馈。
5. **系统托盘与窗口行为**：托盘图标+双击恢复+右键菜单（显示/退出）；app_settings 键 `ui_settings`（minimize_to_tray/close_action，默认 exit）；关闭仍走原安全收尾流程，绝不强杀线程。
6. **数据纪律**：不存在虚假连接成功；API Key 不进普通日志；页面切换不重复创建数据库连接/后台线程（专项测试对象同一性断言）；本轮**零数据库迁移**（沿用 v6）。
7. **测试**：新增 tests/test_ui_framework.py 30 项；全量 **303 项 OK（69.286s）**，旧 273 项零删除/跳过/放宽、零豁免；windows 真实平台冒烟+11 张页面截图（docs/ui_screenshots_0.1.6/）。详见 docs/测试报告_TP-UI-001.md。

## TP-UI-002 改动摘要（0.1.7，业务页面与 SQLite 数据服务集成）
1. **工作台**：六数据卡片全部来自 SQLite 真实统计（新增"任务总数"，每卡片注明口径）；最近任务双击详情；空库零值+空态；模拟功能明确标注。
2. **任务管理**：按**任务标题与外部任务编号**双字段搜索；状态/时间筛选；详情对话框新增**创建时间**；paused/stopped/needs_review 清晰展示；列表加载异常统一提示不崩溃。
3. **平台同步**：七项统计（获取/新增/重复/wxid不匹配/wxid为空/格式错误/失败）完整展示并**持久化九键**（兼容旧四键）；手动同步防重复（完成/异常/busy 跳过全路径恢复按钮）；界面明示"当前为模拟数据同步，尚未连接真实外部平台"与"API Key 明文保存，加密未实现"。
4. **群配置管理**：映射**新增/修改/删除**（删除二次确认默认 No）+启用停用；**配置变更操作记录**（时间/操作/对象/前后值，界面最近 50 条、服务留痕上限 200 条，随配置 JSON 持久化，重启保留）；三类群名严格区分，无映射不自动等同。
5. **发送记录**：搜索修复为 send_logs 与 tasks **外部编号双来源匹配**；结果标注"成功（模拟）/失败（模拟）"；新增**查看对应任务详情**（按钮+双击）。
6. **人工核验**：操作期间按钮禁用防重复（finally 恢复）；**零绕过 ReviewService**——执行者存活（心跳新鲜）时核验被安全拒绝，任务保持待核验；不宣称 exactly-once。
7. **节点设置**：新增**节点变更记录表**（最近 50 条倒序）；单节点/精确匹配/空值拒绝零回退。
8. **统一异常**：feedback.report_error——用户可读提示+技术日志，八页面与主窗口刷新/保存全接入；敏感信息不进日志。
9. **零迁移**：SCHEMA_VERSION 保持 6，无 DDL；操作记录与九键统计均存既有 app_settings JSON 键内，旧库直接兼容（v5→v6 升级界面可见历史专项验证）。
10. **测试**：新增 tests/test_ui_integration_tp002.py **34 项**；旧 303 项零删除/跳过/放宽（仅 1 处标题版本断言书面豁免）；全量 **337 项 OK（87.260s）**；windows 真实平台冒烟 SMOKE_OK+11 张截图（docs/ui_screenshots_0.1.7/）。详见 docs/测试报告_TP-UI-002.md、docs/新增功能说明_TP-UI-002.md。

## TP-API-001 改动摘要（0.1.8，外部平台模拟 API 系统与真实接口适配架构）
1. **独立模拟平台服务**（mock_platform/，仅标准库，可 `python -m mock_platform --port 8765` 单独启动）：X-API-Key 鉴权（hmac 比较，/health 免鉴权）、GET/POST/PUT/DELETE、JSON 统一错误响应、分页（page/page_size）、增量（updated_since 严格大于）、任务详情/新增（重复 409）/修改/暂停/恢复/停止/取消/软删除（模拟专用）、11 种故障注入（401/403/404/429/500/503/超时/坏JSON/缺字段/分页不完整/增量重复，次数限定自动复位）、fixtures 重置；26 条虚构任务覆盖任务书十三类场景；独立 SQLite 与业务库分离。
2. **真实 HTTP 适配器**（taskpilot/adapters/mock_api_adapter.py）：urllib 真实请求；分页聚合+增量游标；错误映射 401/403→AUTH、其余 HTTPError→SERVER、超时/不可达→NETWORK、坏JSON→FORMAT；ISO 时区→本地 naive；ExternalTask 十字段统一转换；单条坏记录不丢批。**TaskPilot 不读取模拟服务内部数据库。**
3. **真实适配器占位**（real_api_adapter.py）：fetch_tasks 抛 NotImplementedError；UI 真实模式禁用；set_api_mode("real") 拒绝。**hnwb OpenAPI 不可获取，未猜测真实接口；已正式请求提供 openapi.json（缺失文档清单 12 项见已知问题文档）。**
4. **同步引擎增强**：增量游标存 api_config.incremental_cursor（拉取成功即推进，单条坏数据不阻塞；整批失败或节点未配置/修改中保留旧游标防漏拉；清空配置清游标）；任务变更检测（updated_at 推进+内容差异→白名单四字段单事务更新，sending/needs_review/终态只记日志）；wxid 变更不更新归属、不匹配置 paused；统计新增"变更（updated）"键；旧 MockTaskAdapter 路径行为不变。
5. **API 配置页**：API 模式下拉（模拟可选/真实禁用）；常驻横幅"当前连接的是 TaskPilot 本地模拟平台，不是真实业务平台"；测试连接分流（模拟+配置齐→真实 HTTP /health，文案不含"连接成功"）；统计行加"变更 X"；Key 掩码与明文警示保留。
6. **零数据库迁移**：SCHEMA_VERSION 保持 6；api_mode/incremental_cursor 存既有 api_config JSON（默认值补播幂等）。
7. **测试**：新增 tests/test_mock_platform_api.py **57 项**（9 类，全部真实 HTTP）；旧 337 项零删除/跳过/放宽（仅 1 处标题版本断言书面豁免）；全量 **394 项 OK（148.538s）**；windows 真实平台冒烟 SMOKE_OK+13 张截图（docs/ui_screenshots_0.1.8/，含真实 HTTP 同步 21 条入库/外部暂停同步/故障 500 提示）。详见 docs/测试报告_TP-API-001.md、docs/API接口说明_模拟平台_TP-API-001.md。

## TP-API-001-R1 改动摘要（0.1.8-R1，真实平台只读 API 适配与职位消息生成）
1. **DPAPI 密钥安全存储**（security_store.py）：Windows DPAPI（ctypes crypt32，当前用户范围）加密 API Key；失败回退明文＋key_encrypted=False 明示风险；解密失败返回空 Key＋key_decrypt_failed 标记，绝不返密文冒充。set_api_mode 放开 real（须地址+Key，清游标）；test_real_connection 只读探测为 connected_verified 唯一升级入口，失败不升级；legacy test_connection 语义原样保留。
2. **真实只读适配器**（real_api_adapter.py 占位重写）：HnwbReadonlyClient 仅 GET，X-Api-Key 头不进 URL/日志/异常；五接口 task_list/task_detail/group_list/group_label_list/job_info＋health_check；错误矩阵 401/403→AUTH、429→SERVER 限流、90002→AUTH、未知业务码保守 SERVER、超时→NETWORK、坏 JSON→FORMAT；RealApiAdapter 分页聚合/字段映射/raw 保留/空 Key 零请求防护；supports_incremental=False（真实增量语义未验证不宣称）。sync_service._redacted_raw 修复嵌套 raw 凭据脱敏缺口（防 Key 落库）。
3. **职位服务层**：job_models.py（JobInfo 统一标准对象＋JobMessageBuilder 模板可配置，未知占位符拒绝，多职位拼接不静默丢失，缺字段"（未提供）"不虚构）；job_info_service.py（职位 ID 只认明确命名键，messages JSON 字符串递归解析，非法明确报错不猜测；端到端任一失败整体拒绝）；job_detail_url.py（URL 集中管理：/job/{id} 网页格式首页实测可开；/pages/jobs/detail 小程序路径 verified=False 如实标注；ID 白名单防路径注入）。
4. **外部群映射**（group_mapping_service.py）：外部群 chat_id→本机企微群名**人工映射（零自动关联）**；群列表/标签只读缓存（app_settings 单键）；操作留痕上限 200。群配置页新增外部群标识映射区（只读拉取/7 列表/建立覆盖解除映射）。
5. **UI 增量**（沿用 TP-UI-001 规范，未重新设计）：APP_VERSION 0.1.8-R1；PlatformQueryWorker 后台只读查询（防重叠，队列连接，关闭安全停止）；同步页 real 选项启用＋模式文案切换＋DPAPI 提示＋职位消息模板对话框；任务详情职位消息预览（只读生成不发送）；工作台连接状态四态；同步结果"[真实只读同步]"标注。
6. **零数据库迁移**：SCHEMA_VERSION 保持 6；加密 Key/群映射缓存/职位模板均存既有 app_settings JSON 键。
7. **测试**：新增 tests/test_real_api_tp001r1.py **84 项**（11 类，本地桩仅 GET，故障注入 9 种，虚构脱敏数据）；A 类模拟专项 57 项无退化；全量 **478 项 OK（132.471s）**；旧测试零删除/跳过/放宽（3 处断言按任务书 §二/§六 书面豁免）；windows 冒烟 SMOKE_OK **16 张截图**（docs/ui_screenshots_0.1.8-R1/）。首跑 82 过 2 败如实记录并修复（测试键名笔误＋源码嵌套 raw 脱敏真实缺陷）。详见 docs/测试报告_TP-API-001-R1.md。
8. **未完成项（如实标注）**：真实平台带 Key 调用未执行（OpenAPI JSON＋只读 Key 待用户提供）——messages 真实脱敏样例、/job/info 真实字段、分页真实语义、/pages/jobs/detail 小程序访问方式均未验证（验收 §九.4/5/7 未闭环）；真实企微发送仍禁用；exactly-once 未实现（TP-015 保留）。

## 节点 wxid 配置（0.1.4 规则保留）
- **一台电脑只有一个节点 wxid**，持久化在 `app_settings` 键 `node_config`（JSON：wxid/state/configured_at/version），重启后仍然有效。
- 入口：主界面"**节点配置**"按钮；没有新增第二个节点的按钮。
- 修改节点需**二次确认**；0.1.5 起修改流程为：抢修改锁→等待在途发送完成（默认 10 秒，失联者转 needs_review）→写新配置（version+1）→不匹配的 pending/retry_wait 置 failed 记原因→删锁。**0.1.5.1 起：延长等待后仍有存活执行者时本次修改被安全取消（配置不变、锁释放、明确提示），绝不强制接管存活执行者**。**不删除任何历史任务与日志**；sending 任务不被强制改写。
- 匹配规则：strip 后**字符串精确全等**；空/NULL/纯空格一律拒绝；禁止模糊/包含/默认账号匹配。
- 节点变更日志键 `node_change_log`（时间/前后 wxid/操作/结果），不含凭据。

## 历史数据库升级（v0/v1/v2/v3 → v4 → v5 → v6，只增不改不删）
- 0.1.4 的 v3 三分支规则保留：历史 wx_accounts 0 条→未配置；1 条→自动迁移为唯一节点；多条→待确认（不擅选不删除，界面单选确认后恢复）。
- v4 新增：tasks.review_reason、send_logs.execution_id/external_task_id 三列；send_executions/send_leases/review_logs 三表；node_config 补 version。旧日志 external_task_id 仅回填空值。
- **v5 新增（复审 P0-2）**：send_leases 增 heartbeat_at/fence_token 两列；活跃租约心跳回填为 acquired_at（避免升级瞬间被误判失联）。只增列，不改不删。
- **v6 新增（TP-016）**：tasks 增 title/external_status/external_created_at/external_updated_at/synced_at/sync_error 六列（历史任务默认值补齐，调度行为不变）；新表 task_external_meta（外部十字段快照+脱敏原始报文摘要，external_task_id UNIQUE）与 sync_status_logs（外部状态变化日志）+索引；app_settings 补播 api_config/api_task_group_config 默认键（已存在不覆盖，空库与升级库一致）。历史任务/发送日志/执行记录/核验记录/租约零删改。
- 升级不丢任何任务、日志、账号与设置（v3/v4 直升与 v0 链式升级逐行比对测试+失败回滚注入测试+v6 兼容测试）。旧程序对 v4/v5/v6 库拒绝打开（保护数据）；升级前建议备份（方案见迁移说明第七章第 2 节）。

## 当前版本状态（请务必阅读）
| 模块 | 状态 | 说明 |
|---|---|---|
| 桌面界面 | 已测试（自动化） | TP-UI-001 统一框架（导航+顶栏+十页+托盘）；offscreen 57 项 GUI 测试（20+7+30）通过 + windows 原生冒烟通过（十页切换/最大化/缩放/安全关闭/11 张截图）；**人工桌面交互未验证** |
| SQLite | 已实现 | 结构版本 **6**（v3→v4→v5→v6 只增不改不删）；独立连接 + busy_timeout，多线程/多进程并发已测试 |
| 单节点 wxid 规则 | 已实现 | 五层校验链保留；44 项规则测试全过 |
| 发送授权与并发协调 | 已实现（本地） | 授权租约+节点快照版本+修改锁+**心跳续租+存活确认+fencing**（复审 P0-2）；节点并发与心跳隔离专项测试 |
| needs_review 与人工核验 | 已实现 | 不自动重发/不被领取；确认已发送/未发送闭环+核验日志；6 项服务+7 项 GUI 测试 |
| 幂等保护 | 本地基础已实现 | 唯一执行记录+幂等键+在途互斥+事务一致；**端到端 exactly-once 未实现** |
| 调度可靠性 | 已实现（模拟发送验证） | 原子认领→sending→终态事务；超时恢复**一律转 needs_review**（不再自动重发）；多进程恰一次执行 |
| 失败重试 | 已实现 | retry_wait+线性退避；总执行=1+max_retries（不含首次）；与 needs_review 明确区分 |
| 执行中任务保护 | 已实现 | sending 禁止编辑/删除；节点变更不改写 sending |
| 后台执行 | 已实现 | QThread+worker；停止标志+超时保护+重试收尾，不 terminate |
| API 同步 | 已实现（模拟真实 HTTP＋真实只读适配） | 模拟平台经 HttpMockApiAdapter 真实 HTTP 请求（分页/增量/变更/状态/异常）；0.1.8-R1 起真实 hnwb.net 只读适配器已实现（五接口/错误矩阵/脱敏，本地桩 84 项验证）；**真实平台带 Key 调用待 OpenAPI JSON＋只读 Key，未完成真实验证** |
| 模拟平台服务 | 已实现（模拟专用） | mock_platform/ 独立 HTTP 服务（鉴权/分页/增量/CRUD/状态/故障注入），可单独启动；接口全部为模拟约定，非真实平台接口 |
| 外部平台 API 配置 | 已实现（本地） | 地址校验/Key 掩码/持久化；0.1.8-R1 起 **DPAPI 加密存储已实现**（失败回退明文＋明示风险）；真实模式只读连接测试（成功才升级 connected_verified） |
| API 任务群配置 | 已实现（配置级＋外部群映射） | 默认群名/启停/原始群名保留；0.1.8-R1 起外部群 chat_id→本机群名**人工映射界面已实现**（零自动关联）＋群列表/标签只读缓存 |
| 外部状态映射 | 框架已实现 | 五态映射+未知状态保守处理+sending 遵守发送保护；真实状态字段待 API 文档 |
| 企业微信发送 | **仅模拟** | MockWeComSender（GuardedSender 守卫+发送授权），不操作真实企业微信 |
| 一机一码授权 | **仅占位** | 未连接授权服务器（本轮未改授权规则） |
| 日志 | 已实现 | 滚动日志；发送日志含 attempt/execution_id/external_task_id；核验日志；节点变更日志无凭据 |
| EXE | 未打包 | 当前交付为源码 ZIP |

## 任务状态机（概要，0.1.5）
```
pending ──原子认领+发送授权──▶ sending ──成功──▶ simulated（终态）
retry_wait ──到期认领+授权──▶ sending ──可重试失败且未达上限──▶ retry_wait
sending ──不可重试错误/达重试上限──▶ failed（终态，记 last_error）
sending ──认领超时且心跳失联/发送器异常/节点修改等待超时──▶ needs_review（不自动重发、不被调度领取）
sending ──认领超时但执行者心跳存活──▶ 保持 sending（不接管，等真实执行完成；复审 P0-2）
sending ──已认领但授权遇节点修改锁──▶ pending（安全回队，不计失败；复审 P0-3）
needs_review ──人工确认已发送（原因必填+二次确认+核验日志）──▶ simulated（终态）
needs_review ──人工确认未发送（原因必填+二次确认+核验日志）──▶ pending（保留 retry_count，再授权执行序号独立递增）
节点未配置/待确认：调度入口门控；节点修改锁存在：拒绝新发送授权（已认领者安全回队）
认领后节点校验不通过 / GuardedSender 拒绝 / 其他授权失败：failed 终态（不重试）
节点变更：等在途排空（超时转核验）→ 新配置 version+1 → 不匹配 pending/retry_wait 置 failed
sending 期间：禁止编辑、禁止删除（数据层+UI 双保护）
```
完整设计见 `docs/数据库迁移与状态机说明.md`（文末含 0.1.3 / 0.1.4 / 0.1.5 / 0.1.5.1 / 0.1.6 修订节）。0.1.6 新增本地状态 paused/stopped/completed/cancelled（外部状态映射落库，均不被调度领取）；外部停止/暂停作用于 sending 任务时一律转 needs_review，既有发送保护不变。

## 配置说明
- 数据目录：默认 `~/.taskpilot/`，可用环境变量 `TASKPILOT_DATA_DIR` 覆盖；数据库为其中 `taskpilot.db`。
- **节点配置**：键 `node_config`（JSON：wxid/state/configured_at/version），由 NodeService 统一管理，请勿手改。
- **节点修改锁**：键 `node_change_lock`（修改期间存在；崩溃遗留由恢复扫描按认领超时阈值清理），请勿手改。
- **节点变更日志**：键 `node_change_log`（JSON 数组），无凭据。
- **隔离令牌**：键 `fence:<任务ID>`（复审 P0-2；接管时轮换使旧执行者失效），由授权服务管理，请勿手改。
- **心跳间隔**：代码参数 heartbeat_interval，默认 5 秒（发送期间 daemon 线程续租）；须显著小于认领超时阈值。
- 同步间隔：键 `sync_interval_seconds`，默认 30 秒（5–3600）；界面"同步设置"与"外部平台配置"均可改。
- **外部平台 API 配置**（0.1.6；0.1.8 扩展）：键 `api_config`（JSON：base_url/api_key/auto_sync_enabled/connection_state/last_sync_at/last_sync_result/last_sync_error，**0.1.8 新增 api_mode（"mock"默认/"real"）与 incremental_cursor（增量游标，成功同步才推进，清空配置重置）**），由 ApiConfigService 统一管理，请勿手改。**0.1.8-R1 起 real 模式启用（须地址+Key），api_key 经 DPAPI 加密保存（key_encrypted 标记；DPAPI 失败回退明文并明示风险）**；日志与界面一律掩码。connection_state 含 unconfigured/mock_only/real_configured/connected_verified，只有真实只读连接测试成功才升级 connected_verified，不伪造连接成功。外部群映射/群与标签缓存、职位消息模板另存 app_settings JSON 键（零迁移）。
- **API 任务群配置**（0.1.6）：键 `api_task_group_config`（JSON：enabled/default_group_name/mapping_ready/mappings），由 TaskGroupService 管理；mappings 为后续群名映射预留，当前无规则时外部群名不自动等同企微群名。
- **界面设置**（TP-UI-001）：键 `ui_settings`（JSON：minimize_to_tray/close_action），默认 `{"minimize_to_tray": true, "close_action": "exit"}`；close_action 可选 ask（关闭时三选弹窗）/exit（直接安全退出）/tray（最小化到托盘）。读取带默认值回退，无需迁移。
- 最大重试次数：键 `max_retries`，默认 3（0–10）。**重试次数不含首次执行；总执行 = 1 + max_retries**。库中无该键按 0 处理。
- 重试退避基数：键 `retry_backoff_seconds`，默认 60 秒（1–3600）；第 n 次重试等待 n×基数秒。
- 认领超时阈值：键 `claim_timeout_seconds`，默认 300 秒（10–86400）。**接入真实发送后必须大于真实发送最大耗时。**
- 节点修改在途等待：默认 10 秒（代码参数 lease_wait_seconds，超时在途转 needs_review）；接入真实发送后应调大。
- 调度扫描周期：固定 5 秒（GUI 定时器触发后台扫描）。

## 时间约定（重要）
- `scheduled_at` / `next_retry_at` / `claimed_at` 时间部分：**本地时间、无时区后缀**，格式 `YYYY-MM-DDTHH:MM:SS`。
- `created_at` / `updated_at`：SQLite `CURRENT_TIMESTAMP`，**UTC、空格分隔**（0.1.0 遗留语义，本轮未改）。
- `claimed_at` 完整格式 `时间#任务ID`（认领凭据），前 19 位为认领时间。

## 常见问题
- **启动提示未安装 PySide6**：按上文安装依赖；核心测试不需要 PySide6（GUI 测试自动跳过）。
- **提示"数据库版本不受支持"**：库由更高版本程序创建，请升级程序；本版本不会修改该库。
- **旧库升级会丢数据吗？** 不会。v0→v6 逐级自动迁移，任务、日志、账号、设置原样保留（逐行比对+回滚注入+v6 兼容测试）。
- **历史库里有多个账号怎么办？** 升级后待确认并暂停执行；"节点配置"界面单选唯一节点确认，其余保留为停用档案。
- **任务 wxid 与节点不一致 / 为空会怎样？** 导入拒绝、创建拒绝、执行拒绝（failed 记原因），不会发送、不会静默分配。
- **任务显示"待人工核验"怎么办？** 打开主窗口"**待核验任务**"：查看执行日志后，确认已发送（记录成功不再重发）或确认未发送并重新入队；两种操作都需二次确认并填写原因。**程序不会自动重发这类任务。**
- **为什么超时任务不再自动重试？** 真实发送可能"已发出但未记录成功"，自动重试会重复发送。0.1.5 起不确定结果一律转人工核验（宁可等待，不冒险重发）。
- **修改节点后旧任务怎么办？** 不匹配未完成任务置 failed 记原因；在途发送安全完成或转核验；历史任务与日志原样保留。被清扫任务为终态，改回原节点不自动恢复。
- **编辑正在执行（sending）的任务会怎样？** 拒绝并提示"任务正在执行中"；删除同样拒绝。
- **关闭程序时后台任务没跑完怎么办？** 窗口保持不销毁，定时重试收尾（最多 3 次），绝不强杀线程。

## 安全与使用提醒
- 0.1.8-R1 是开发测试版，不适用于生产环境。
- **API Key 经 DPAPI 加密保存（0.1.8-R1 起）**：DPAPI 不可用时回退明文并明示风险；请勿在共用电脑填写真实密钥；Key 不会进入日志、异常输出、界面明文与 Git。
- **真实平台只读适配已实现，真实验证未完成**：全部同步/职位验证为本地桩（模拟真实 HTTP 通信）；真实平台带 Key 调用待用户提供 OpenAPI JSON＋只读 Key，未用桩结果冒充真实验证。模拟模式"测试连接"对本地模拟平台发起真实 HTTP /health 探测；真实模式只读连接测试成功才升级 connected_verified，不伪造成功。
- **端到端 exactly-once 未实现**：本地幂等基础+needs_review 兜底；接入真实发送前必须实现平台侧幂等确认（IdempotentSenderAdapter 接口已预留）。
- 真实企微自动化需另行设计、授权并在测试环境验证；本版本不包含该能力。
- 授权模块只是接口骨架，不能作为软件授权或防破解措施。
- 请勿在源码、日志、测试样例中写入密钥、令牌、密码或真实个人数据。

## 交付文档索引（0.1.6）
- `TASKPILOT_PROJECT_STATE.md`：项目状态
- `CHANGELOG.md`：变更日志（含完整 Commit ID）
- `docs/新增功能说明_0.1.6.md`：功能详解 + **模拟真实对照表**
- `docs/测试报告_0.1.6.md`：真实执行记录（全量 273 项 + 专项 74 项 + 五类标注 + 豁免表）
- `docs/测试日志_0.1.6.md`：unittest 原始输出全文（273 项逐条）
- `docs/文件修改清单_0.1.6.md`：逐文件变更、接口变化、兼容性影响
- `docs/已知问题与下一步建议_0.1.6.md`：已知限制、风险、下一步
- `docs/PR材料_TP-016.md`：合并请求审核材料（分支/完整 Commit ID/审核关注点，含 TP-UI-001 增补）
- `docs/UI设计规范_TP-UI-001.md`：**正式版 UI 长期设计基准**（色彩/组件/导航/数据纪律/扩展规则）
- `docs/测试报告_TP-UI-001.md`：界面框架轮真实执行记录（全量 303 项 + 专项 30 项 + 五类标注 + §9 验收对照）
- `docs/测试日志_TP-UI-001.md`：unittest 原始输出全文（303 项逐条）
- `docs/文件修改清单_TP-UI-001.md`：逐文件变更与兼容性影响（本轮零迁移）
- `docs/已知问题与下一步建议_TP-UI-001.md`：已实现/尚未实现清单 + 模拟真实对照表 + 已知问题风险
- `docs/ui_screenshots_0.1.6/`：UI 页面截图 11 张（windows 真实平台采集）
- `docs/数据库迁移与状态机说明.md`：状态机 + 迁移方案（文末 0.1.3 / 0.1.4 / 0.1.5 / 0.1.5.1 / 0.1.6 修订节）
- `docs/线程生命周期管理说明_0.1.3.md`：后台线程方案（沿用未改）
- **0.1.8（TP-API-001）**：`docs/交付报告_TP-API-001.md`、`docs/API接口说明_模拟平台_TP-API-001.md`、`docs/API字段映射说明_TP-API-001.md`、`docs/模拟任务数据说明_TP-API-001.md`、`docs/数据库兼容说明_TP-API-001.md`（零迁移）、`docs/测试报告_TP-API-001.md`（394 项+57 项+五类标注+§12 十八项对照）、`docs/测试日志_TP-API-001.md`、`docs/新增测试日志_TP-API-001.md`、`docs/冒烟日志_TP-API-001.md`、`docs/新增功能说明_TP-API-001.md`（含启动操作+模拟真实对照表）、`docs/已知问题与下一步建议_TP-API-001.md`（含 hnwb 查证结论+缺失文档清单）、`docs/文件修改清单_TP-API-001.md`、`docs/ui_screenshots_0.1.8/`（13 张）
- **0.1.8-R1（TP-API-001-R1）**：`docs/交付报告_TP-API-001-R1.md`（验收 14 条逐条状态+未完成清单）、`docs/OpenAPI接口映射_TP-API-001-R1.md`、`docs/job_info字段映射表_TP-API-001-R1.md`、`docs/职位ID解析与messages结构说明_TP-API-001-R1.md`、`docs/职位详情页面链接验证报告_TP-API-001-R1.md`、`docs/职位消息生成示例_TP-API-001-R1.md`、`docs/模拟与真实功能对照表_TP-API-001-R1.md`、`docs/已知问题与下一步建议_TP-API-001-R1.md`、`docs/测试报告_TP-API-001-R1.md`（478 项+84 项+3 处豁免）、`docs/冒烟日志_TP-API-001-R1.md`（16 张截图）、`docs/文件修改清单_TP-API-001-R1.md`、`docs/test_logs/full_regression_0.1.8-R1.log`＋`new_tests_0.1.8-R1.log`（原始日志，随 ZIP 交付不入 Git）、`docs/ui_screenshots_0.1.8-R1/`（16 张，随 ZIP 交付不入 Git）
- **0.1.9-INT1（TP-INT-001 集成）**：`docs/交付报告_TP-INT-001.md`、`docs/集成测试报告_TP-INT-001.md`、`docs/冲突处理说明_TP-INT-001.md`、`docs/文件修改清单_TP-INT-001.md`、`docs/已知问题与下一步建议_TP-INT-001.md`、原始日志 `docs/test_logs/full_regression_0.1.9-INT1.log`（695 项）＋`special_0.1.9-INT1.log`（22 项）＋`compileall_0.1.9-INT1.log`＋`smoke_0.1.9-INT1.log`、`docs/ui_screenshots_0.1.9-INT1/`（8 张，随 ZIP 交付）
- 0.1.2 / 0.1.3 / 0.1.4 / 0.1.5 / 0.1.5.1 / 0.1.6 / 0.1.7 历史文档原样保留供追溯