# CHANGELOG

## 0.2.1 候选版（2026-12-24）——TP-ROADMAP-001 阶段 4~11 连续开发（GROUP/LIC/SEC/SET/API-002/CALLBACK/NOTIFY/OPS/REL）

开发分支 `feature/TP-UI-STD-002-ui004-redesign`（基线 HEAD `6f7f8becbb6d67ba786c23e90b7253093e31b6e8`）。按用户指令本批改动**未提交 Git、未推送**，全部阶段本地开发完成后等待用户确认统一提交。**0.2.1 为候选版本，未经 ChatGPT 独立总验收，不构成正式发布。** 数据库 SCHEMA_VERSION 9（迁移链见 `taskpilot/migrations.py`）。

### 各阶段摘要（均已本地开发+功能测试，详见对应 `docs/development_tasks/TP-*_实现说明.md` 与 `docs/test_logs/`）
- **TP-GROUP-001**：群配置管理增强（群列表/映射/规则）。
- **TP-LIC-001**：授权与激活码本地校验链路（离线口径，授权服务器未上线如实标注）。
- **TP-SEC-001**：安全加固（凭据存储、脱敏、fail-closed 守卫）。
- **TP-SET-001**：设置页整合与配置持久化。
- **TP-API-002**：外部平台增量同步与状态隔离（**真实带 Key 联调挂阻塞**：hnwb 旧 Key 已暴露禁用、轮换 Key 待安全渠道；sxjob 无真实请求）。
- **TP-CALLBACK-001**：内部事件总线与回调契约（**外部真实 Webhook 挂阻塞**，对端契约缺失，仅内部总线+模拟转发层）。
- **TP-NOTIFY-001**：应用内通知中心+系统托盘（notifications 表、事件订阅 5 路、抑制合并；**外部企微/飞书渠道挂阻塞**）。专项 30 项通过。
- **TP-OPS-001**：运维加固——备份服务（SQLite backup API 一致性快照+SHA-256 清单+保留 10 份+磁盘不足 fail closed）、启动自检、诊断面板（六节，update 如实 `not_configured`）、日志尾部查看、全局异常兜底。专项 32/32、回归 77/77、全量 1005 项仅 4 项既有 UI 基线失败。
- **TP-REL-001**：Windows 打包发布——APP_VERSION 升 0.2.1；PyInstaller 6.22.3 onedir 绿色版构建成功（exit 0）；EXE 冒烟通过（临时数据目录，schema v9 建库、调度门控、通知抑制，无异常）；EXE SHA-256 `ef61ce62…014e1f`、便携 zip（42,141,479 B）SHA-256 `51e99974…af9422`。**安装包（Setup/MSI）未实现；干净环境/非管理员/空格路径/杀软/断网/升级回滚兼容性矩阵未验证**，详见实现说明。

### 如实限制
- 真实企业微信发送**未实现**（Mock Sender，SIMULATED 强标注）；模拟功能与真实功能全程严格区分。
- 自动更新**未实现**（更新服务器未上线）。
- 全量回归存在 4 项既有 UI 基线失败（test_tp_int001.test_system_states_truthful + test_ui_std002_redesign×3），未用删测试/放宽断言掩盖。

## 0.1.9-INT1 集成候选版（2026-12-23）——TP-INT-001：R3 API 与 0.1.9 工作台集成修正

集成分支 `feature/TP-INT-001-r3-ui003-integration`；将 `feature/TP-API-001-R3-hardening`（`e55b7934c3299045e48f7111e723c0e420381e63`）merge（`--no-ff`）入 UI-003 基线（`cb04d97405c4f03c92734bda9a1f9ea79e0b7d73`，起点 `06c8801b7fead45be4b4a06019e023fc14735dc7`），merge commit `796e21f468f1504a6b9d65575cee1e073e91a50b`（双父保留两条历史）。版本 `0.1.9-INT1`；**数据库 v6 零迁移**；未合并 main/develop，未改源分支，未 force push，未打 Tag；**待 ChatGPT 独立审核**。

### 集成修复（合并后提交）
- **fix(workbench)**（`df57a85`）：`WorkbenchService.get_stats()/get_system_states()` 今日统计改 `business_now()`（Asia/Shanghai）；`topbar._tick_time` 改 `business_now()` 并标注「（北京时间）」；`migrations._now_str` 改 `business_now_str()`；`dashboard` 统计时间文案改北京时间。**另修真实 UI 缺陷**：`dashboard_page._on_task_selected()` 末尾补 `_refresh_control_bar()`（选中任务后控制栏按钮沿用上一任务状态，待核验任务可能误显可用按钮）。两处测试夹具 `TODAY` 改 `business_now()`（夹具须与业务时区同口径，书面理由已写入注释，非放宽断言）。
- **fix(security)**（`ae1c129`）：`repository.add_send_log()` 的 `detail` 落库前统一 `sanitize_text()`（兜底 Key 等凭据经 send_logs 进入事件流/导出；中文全角冒号文案不受影响）。
- **docs(r3)**（`2eba947`）：修正 `docs/交付报告_TP-API-001-R3.md` §4「1创建中→pending」为「paused（状态待核验，非永久冻结）」，与代码 `REAL_STATUS_MAP[1]="paused"` 及《状态映射核对说明》一致；全仓无其他矛盾。1–7 逐项复核通过：3/7 在途落 paused 不可调度、4/5/6 终态不复活、未知/null fail closed。
- **test(int)**（`46ca3d2`）：新增 `tests/test_tp_int001.py` **22 项**（R3 与 WorkbenchService 同载、双平台配置隔离与 Key 不出 UI/事件导出、UTC/Asia-Shanghai/LA 三时区子进程一致、状态映射权威表与终态防复活、空库四卡全零、筛选/详情/账簿、needs_review 无快捷重发、模拟发送标注）。

### 合并冲突（2 处人工冲突，逐项分析未整目录覆盖）
1. `taskpilot/config.py`：`APP_VERSION` 取 `0.1.9-INT1`（集成候选版）。
2. `taskpilot/ui/pages/dashboard_page.py`：`_refresh_impl` 保留 UI-003 的 `WorkbenchService.get_stats()` 服务链，R3 旧 `repo.dashboard_stats` 直连链路在 UI 重写后已不存在、弃用；R3 业务时区意图由服务层 `business_now()` 吸收。
3. `taskpilot/repository.py` 自动合并成功（R3 改动与 UI-003 新增 5 只读方法共存）。

### 测试记录（真实执行）
- 全量回归：**695 项 OK（0 失败 0 错误 0 跳过，299.667s）**＝R3 622＋UI-003 621−R2 570＋集成专项 22；原始日志 `docs/test_logs/full_regression_0.1.9-INT1.log`。
- 集成专项 22 项 OK（6.999s，`docs/test_logs/special_0.1.9-INT1.log`）；compileall 无错误（`compileall_0.1.9-INT1.log`）。
- windows 真实渲染冒烟 **SMOKE_OK 8 张截图**（`docs/ui_screenshots_0.1.9-INT1/`：空状态/任务详情/双平台状态/需人工核验/人工核验页/模拟模式/窄窗抽屉/最大化，合成虚构数据＋本机 mock_platform HTTP）。
- 旧测试零删除/零跳过/零放宽；仅 2 处 `TODAY` 夹具适配（理由见集成测试报告第五节）。
- 过程问题如实记录：冒烟暴露控制栏刷新缺陷（已修）、`test_key_not_in_event_export` 暴露落库脱敏缺口（已修）、`hnwb=同步异常` 为既有测试约定口径（非缺陷）。

### 新增文档
`docs/交付报告_TP-INT-001.md`、`docs/集成测试报告_TP-INT-001.md`、`docs/冲突处理说明_TP-INT-001.md`、`docs/文件修改清单_TP-INT-001.md`、`docs/已知问题与下一步建议_TP-INT-001.md`、四份 0.1.9-INT1 原始日志、8 张截图；README/STATE 升 0.1.9-INT1。

### 如实记录的限制
- hnwb 真实带 Key 联调未执行（旧 Key 已暴露禁用、轮换 Key 待安全渠道提供）；sxjob 本次无真实请求（仅 R2 历史只读验证）；真实企微发送仍为模拟；exactly-once 未实现。集成通过 ≠ 真实平台链路验收通过。

## 0.1.8-R1 开发测试版（2026-12-22）——TP-API-001-R1 真实平台只读 API 适配与职位消息生成

基线：TP-API-001 收口 HEAD `ba0a312760fb302f0a3dd490d376f15fceb27030`（feature/TP-API-001-mock-platform-api，**待审核未合并**）。原分支增量开发，模拟平台与既有功能零重写。**零数据库迁移（沿用 v6）**：DPAPI 加密 Key/群映射缓存/职位消息模板均存既有 app_settings JSON 键。全量 **478 项 OK（132.471s）**＝337 基线＋57 模拟专项＋84 R1 专项（本地桩）。旧测试零删除/跳过/放宽（3 处断言按 R1 任务书 §二/§六 书面豁免）。**真实平台带 Key 验证未完成（OpenAPI JSON 与只读 Key 待用户提供），全部如实标注，未用桩结果冒充。**

### 新增
- **feat(security)**：security_store.py——Windows DPAPI（ctypes crypt32，当前用户范围）加密存储 API Key；失败回退明文＋key_encrypted=False 明示风险；解密失败返回空 Key＋key_decrypt_failed 标记，绝不返密文冒充。api_config_service 加密落盘/解密回填；set_api_mode 放开 real（须地址+Key，清游标）；新状态 real_configured/connected_verified；test_real_connection 只读探测（成功唯一升级入口，失败不升级）；legacy test_connection 语义原样保留。
- **feat(api)**：real_api_adapter.py 占位重写——HnwbReadonlyClient（仅 GET，X-Api-Key 头不进 URL/日志/异常；401/403→AUTH、429→SERVER 限流、90002→AUTH、未知业务码保守 SERVER、超时→NETWORK、坏 JSON→FORMAT）；五接口 task_list/task_detail/group_list/group_label_list/job_info＋health_check；RealApiAdapter 分页聚合/字段映射/raw 保留/空 Key 零请求防护/supports_incremental=False（真实增量语义未验证不宣称）。sync_service._redacted_raw 修复嵌套 raw 凭据脱敏缺口（防 Key 落库）。
- **feat(job)**：job_models.py（JobInfo 统一标准对象＋JobMessageBuilder 模板可配置，未知占位符拒绝，多职位拼接不静默丢失，缺字段"（未提供）"不虚构）；job_info_service.py（职位 ID 只认明确命名键，messages JSON 字符串递归解析，非法明确报错不猜测；/job/info 获取映射；端到端任一失败整体拒绝）；job_detail_url.py（URL 集中管理：/job/{id} 网页格式首页实测可开；/pages/jobs/detail 小程序路径 verified=False 如实标注；ID 白名单防路径注入）。
- **feat(group)**：group_mapping_service.py——外部群 chat_id→本机企微群名人工映射（零自动关联）；群列表/标签只读缓存（app_settings 单键）；操作留痕上限 200。
- **feat(ui)**：APP_VERSION 0.1.8-R1；PlatformQueryWorker 后台只读查询（防重叠，队列连接，关闭安全停止）；同步页 real 选项启用＋模式文案切换＋DPAPI 提示＋职位消息模板对话框；群配置页外部群标识映射区（只读拉取/7 列表/建立覆盖解除映射）；任务详情职位消息预览（只读生成不发送）；工作台连接状态四态；同步结果"[真实只读同步]"标注。
- **test(api)**：tests/test_real_api_tp001r1.py 84 项（11 类，本地桩 ThreadingHTTPServer 仅 GET，故障注入 9 种，虚构脱敏数据）：鉴权头/错误矩阵/列表映射/同步引擎/群与标签/DPAPI/模式门控/职位 ID 解析/链接/消息/模板。3 处旧断言书面豁免（real 模式启用/空 Key 防护/选项启用）。

### 测试记录（真实执行）
- compileall 通过；A 类模拟专项 **57 项 OK**（无退化）；R1 专项 **84 项 OK（41.517s）**；全量 **478 项 OK（132.471s，EXIT=0）**。原始日志 docs/test_logs/full_regression_0.1.8-R1.log＋new_tests_0.1.8-R1.log（随 ZIP 交付，不入 Git）。
- 首跑 82 过 2 败如实记录：①测试键名笔误（to_record 输出 created_at/updated_at）修正；②**源码真实缺陷**——_redacted_raw 不清嵌套 raw 凭据→修复后全过（修实现不放宽测试）。
- 环境处置：本机系统代理截获环回 HTTP 致故障注入假失败→测试命令加 NO_PROXY 环回直连（未改系统设置/产品源码）。
- windows 冒烟 **SMOKE_OK 16 张截图**（docs/ui_screenshots_0.1.8-R1/，临时演示库＋虚构数据，Key 掩码；抽查真实只读文案/映射零自动关联/预览按钮正确）。

### 新增文档
OpenAPI接口映射 / job_info字段映射表 / 职位ID解析与messages结构说明 / 职位详情页面链接验证报告 / 职位消息生成示例 / 模拟与真实功能对照表 / 已知问题与下一步建议 / 测试报告 / 冒烟日志 / 文件修改清单 / 交付报告（均 _TP-API-001-R1.md）；README/STATE 升 0.1.8-R1。

### 如实记录的限制（未完成项）
- **真实平台带 Key 调用未执行**（OpenAPI JSON＋只读 Key 待用户提供）：messages 真实脱敏样例、/job/info 真实字段、分页真实语义、/pages/jobs/detail 小程序访问方式均未验证，验收 §九.4/5/7 未闭环。
- 公开无 Key 探测为真实证据：/openapi/ 返回 90002（网关存在）；/pages/jobs/detail 重定向回首页（非普通网页）；/job/2286 浏览器可开。
- 真实企微发送仍禁用；exactly-once 未实现（TP-015 保留）；DPAPI 不可用时明文回退风险明示；真实增量未宣称。

### 删除
- 无文件删除、无测试删除/跳过/放宽（除 3 处书面豁免）。

## 0.1.8 开发测试版（2026-12-22）——TP-API-001 外部平台模拟 API 系统与真实接口适配架构

基线：TP-UI-002 收口 HEAD `b250bcf28ac5cc3345300d0b0a16fd178fece5be`（feature/TP-UI-002-service-integration，**尚未通过审核、未合并 develop**）。新分支 `feature/TP-API-001-mock-platform-api` 增量开发，未推倒重写。**本轮零数据库迁移（沿用 v6）**：api_mode/incremental_cursor 存既有 api_config JSON 键（默认值补播幂等）。核心验收原则达成：模拟平台为独立 HTTP 服务（独立 SQLite），TaskPilot 经 urllib 真实 HTTP 请求通信（鉴权/分页/增量），**不直接调用 Mock 数组、不读取模拟服务内部数据库**。单节点 wxid 规则与发送安全机制零回退；旧 337 项测试零删除/跳过/放宽（仅 1 处窗口标题版本断言书面豁免）。全量 **394 项 OK（148.538s）**＝337 基线 + 57 真实 HTTP 专项。**hnwb.net OpenAPI 文档实测不可获取，未猜测真实接口，已正式请求提供 openapi.json。完成后仅推送功能分支，不合并 PR，待审核。**

### 新增
- **feat(mock-platform)**（`c201196f26441d3899e964ebc31645cb38d1250d`，7 文件 +750）：独立模拟平台 HTTP 服务 mock_platform/（仅标准库 ThreadingHTTPServer，可 `python -m mock_platform --port 8765` 单独启动）：X-API-Key 鉴权（hmac 比较，/health 免鉴权）、GET/POST/PUT/DELETE、JSON 统一错误响应、分页（page/page_size）、增量（updated_since 严格大于）、任务详情/新增（重复 409）/修改/暂停/恢复/停止/取消/软删除（模拟专用）、11 种故障注入（401/403/404/429/500/503/超时/坏JSON/缺字段/分页不完整/增量重复，次数限定自动复位）、fixtures 重置；26 条虚构任务（MOCK-API-001..026）覆盖任务书十三类场景；时间统一 canonical_iso（+0800）防混合格式游标误判。
- **feat(sync)**（`e64af3807ba2f0345f95996c2736f7b0d8baab38`，7 文件 +465/−5）：HttpMockApiAdapter（urllib 真实请求；分页聚合 page_size=10 上限 1000 页；增量游标；错误映射 401/403→AUTH、其余 HTTPError→SERVER、超时/不可达→NETWORK、坏JSON→FORMAT；ISO 时区→本地 naive；ExternalTask 十字段统一转换；单条坏记录不丢批）；RealApiAdapter 占位（fetch_tasks 抛 NotImplementedError，未猜测真实接口）；repository.apply_external_content_update（白名单四字段单事务条件 UPDATE+状态日志，allowed_from 保护）；同步引擎增量分支（拉取成功即推进游标，单条坏数据不阻塞；整批失败或节点未配置/修改中保留旧游标防漏拉）+_apply_content_change（updated_at 推进+内容差异才更新；wxid 变更不更新归属、不匹配置 paused；sending/needs_review/终态只记日志）+统计新增 updated 键；ApiConfigService 增 api_mode/incremental_cursor/set_api_mode（real 拒绝）/test_mock_connection（真实 HTTP /health，文案不含"连接成功"），旧 test_connection 一字未动；migrations API_CONFIG_DEFAULT 补两键（零 DDL）。
- **feat(ui)**（`fd0e86675e1d07d3003f9763263c96d18807b89a`，3 文件 +69/−10）：APP_VERSION 0.1.8；API 模式下拉（模拟可选/真实禁用+说明）；模拟模式常驻醒目横幅"当前连接的是 TaskPilot 本地模拟平台，不是真实业务平台"；测试连接按模式分流；统计行加"变更 X"；MainWindow 按配置自动装配 HttpMockApiAdapter（签名变化重建，后台线程不重建）；Key 掩码与明文警示原样保留。
- **test(api)**（`04e5b035437db43bc61d2a3564a1a0354a9fe015`，2 文件 +723/−1）：tests/test_mock_platform_api.py 57 项（9 类，全部真实 HTTP：启动鉴权6/分页2/增量5/CRUD6/节点字段4/去重变更7/故障注入13/模式连接8/UI同步6）；test_ui_framework 标题断言 0.1.8 适配（唯一书面豁免）。

### 测试记录（真实执行）
- `python -m compileall -q taskpilot tests mock_platform main.py` → 通过。
- 专项 `python -X utf8 -m unittest tests.test_mock_platform_api -v`（offscreen）→ **Ran 57 tests in 61.201s OK**。
- 全量 `python -X utf8 -m unittest discover -s tests -v`（offscreen）→ **Ran 394 tests in 148.538s OK**（core27/reliability37/stability17/gui20/node_rule44/send_safety54/api_sync74/ui_framework30/ui_integration34/mock_platform_api57）。
- windows 真实平台冒烟 **SMOKE_OK pages=13**（真实 HTTP 手动同步 21 条入库/外部暂停 MOCK-API-001→paused 同步落库/故障注入 500 错误提示且 21 条任务保留/最大化还原/缩放 1280→1060/安全关闭）；13 张截图 docs/ui_screenshots_0.1.8/。
- 测试过程问题如实记录（修实现不放宽测试）：MockDataStore 普通 Lock 重入死锁→RLock；bad_json/timeout 响应后挂起→close_connection；fixtures "+08:00" 与服务端 "+0800" 混存致游标等值误判→canonical_iso 规范化。详见测试报告第四节。

### 新增文档
- docs/API接口说明_模拟平台_TP-API-001.md、API字段映射说明_TP-API-001.md、模拟任务数据说明_TP-API-001.md、数据库兼容说明_TP-API-001.md、测试报告_TP-API-001.md（§12 十八项对照+五类标注）、测试日志_TP-API-001.md（394 项逐条全文）、新增测试日志_TP-API-001.md（57 项全文）、冒烟日志_TP-API-001.md、文件修改清单_TP-API-001.md、新增功能说明_TP-API-001.md（含启动操作+模拟真实对照表）、已知问题与下一步建议_TP-API-001.md（含 hnwb 查证结论+12 项缺失文档清单）、交付报告_TP-API-001.md；原始 .log 三件随 ZIP 交付（.gitignore 排除 *.log）。

### 如实记录的限制
- 全部同步/状态/异常验证为**模拟环境**（本地模拟平台，真实 HTTP 通信），不是真实业务平台；模拟接口全部标注"模拟专用"，不得据此宣称真实平台支持。
- **发送安全问题与 API Key 明文存储继续保留在待处理问题清单，未标记已解决**；端到端 exactly-once 未实现。
- hnwb.net OpenAPI 不可获取（实测为"怀宁微帮"招聘门户，openapi.json 被 SPA 兜底返回首页 HTML）；真实模式禁用，RealApiAdapter 仅占位；已正式请求提供 openapi.json。
- 增量-only 的删除盲区：外部软删除不自动取消本地已导入任务（真实删除语义待文档，保守保留本地状态）。

### 删除
- 无文件删除、无测试删除/跳过/放宽（除 1 处版本断言书面豁免）。

## 0.1.7 开发测试版（2026-12-22）——TP-UI-002 业务页面与 SQLite 数据服务集成

基线：TP-UI-001 收口 HEAD `1ece6a7ac2fef5e27a5dbd05b2a2e74fd06b1baa`（feature/TP-016-api-sync-foundation，**尚未通过审核、未合并 develop**）。新分支 `feature/TP-UI-002-service-integration` 增量开发，未推倒重写。**本轮零数据库迁移（沿用 v6）**：群配置操作记录与九键同步统计均存既有 app_settings JSON 键内，旧库直接兼容。单节点 wxid 规则与发送安全机制零回退；旧 303 项测试零删除/跳过/放宽（仅 1 处窗口标题版本断言书面豁免）。全量 **337 项 OK（87.260s）**＝303 基线 + 34 集成专项。**完成后仅推送功能分支，不合并 PR，待审核。**

### 新增
- **feat(service)**（`5482b6883e2004b3108543f04b2876c635c96913`，4 文件 +128/−18）：APP_VERSION 0.1.7；record_sync_result 扩展九键持久化（fetched/inserted/skipped/duplicate_skipped/wxid_mismatch/wxid_empty/format_error/failed/simulated，保留旧四键兼容）；TaskGroupService 映射 add/update/remove + operation_log 留痕（上限 200 条，操作文案中文，空/重复/不存在抛 ValueError）；search_send_logs 外部编号双来源匹配（send_logs.external_task_id OR tasks.external_task_id）。
- **feat(ui)**（`6cad774e1c319f9e31108c2fb5f8c0cdb8b25a39`，9 文件 +462/−93）：工作台第六卡片"任务总数"+口径注明；任务详情增创建时间+搜索双字段 placeholder；同步页七项统计文案+手动同步防重复（done/error/busy-skipped 全路径恢复按钮，修复 busy 分支不恢复缺口）+模拟与明文警示；群配置页重写（映射 CRUD+删除二次确认默认 No+操作记录表 5 列+_acquire/_release 防重复）；发送记录"成功（模拟）/失败（模拟）"+任务详情入口；核验操作期间禁用按钮 finally 恢复+安全拒绝提示；节点页变更记录表（最近 50 条倒序）；feedback.report_error 统一异常（用户可读+logger.exception），八页面与主窗口刷新全接入。
- **test(ui)**（`1e6570119c65034751ff23d8ce6004e85514937c`，+630/−1）：tests/test_ui_integration_tp002.py 34 项（工作台一致性3/任务搜索筛选详情4/慢同步GUI存活3/API配置持久化3/群CRUD4/记录查询2/核验真实服务4/节点规则3/异常处理7/旧库升级1）；test_ui_framework 标题断言 0.1.7 适配（唯一书面豁免）。

### 测试记录（真实执行）
- `python -m compileall -q taskpilot tests main.py` → 通过。
- 专项 `python -X utf8 -m unittest tests.test_ui_integration_tp002 -v`（offscreen）→ **Ran 34 tests in 12.528s OK**。
- 全量 `python -X utf8 -m unittest discover -s tests -v`（offscreen）→ **Ran 337 tests in 87.260s OK**（core27/reliability37/stability17/gui20/node_rule44/send_safety54/api_sync74/ui_framework30/ui_integration34）。
- windows 真实平台冒烟 SMOKE_OK pages=11（启动/十页切换/最大化还原/缩放/安全关闭）；11 张截图 docs/ui_screenshots_0.1.7/。
- 测试过程问题如实记录：首跑模态框未加桩挂起（测试缺陷，加桩修复）；发送记录外部编号搜索失败（实现缺陷，修 repository 双来源匹配，不放宽测试）。详见测试报告第二节。

### 新增文档
- docs/测试报告_TP-UI-002.md、测试日志_TP-UI-002.md（337 项逐条全文）、新增测试日志_TP-UI-002.md（34 项全文）、冒烟日志_TP-UI-002.md、文件修改清单_TP-UI-002.md、新增功能说明_TP-UI-002.md（含零迁移说明+启动操作）、已知问题与下一步建议_TP-UI-002.md（含模拟真实对照表）、PR材料_TP-UI-002.md；原始 .log 三件随 ZIP 交付（.gitignore 排除 *.log）。

### 如实记录的限制
- 发送/同步仍为模拟（界面明确标注）；**发送安全问题与 API Key 明文存储继续保留在待处理问题清单，未标记已解决**；端到端 exactly-once 未实现；操作记录为配置内 JSON 留痕（上限 200 条）非独立审计表；本地毫秒级短查询在 GUI 线程同步执行（耗时同步/调度走 QThread 后台）。

### 删除
- 无文件删除、无测试删除/跳过/放宽（除 1 处版本断言书面豁免）。

## 0.1.6 增量：TP-UI-001 正式版 UI 设计规范与框架（2026-12-22）

基线：TP-016 收口 HEAD `58219f7c5ed89ce605ed9b80816d941b1357357e`（feature/TP-016-api-sync-foundation）。**版本保持 0.1.6，同分支同 ZIP 增量交付，不另起分支**（任务书 §10）。**本轮零数据库迁移（沿用 v6）**；单节点 wxid 规则与发送安全机制零回退；旧 273 项测试零删除/跳过/放宽、零豁免。全量 **303 项 OK（69.286s）**＝273 基线 + 30 界面专项。**完成后仅推送功能分支，不合并 PR，待审核。**

### 新增
- **feat(ui)**（`3669f373409bc46499d2ac98e62781d7c2d9154b`，22 文件 +1799/−46）：统一主窗口壳（Sidebar 固定导航 + TopBar 状态栏 + QStackedWidget 十页，默认 1280×800）；styles/theme.py 唯一视觉来源（蓝色主色/浅色商务/按钮 32/输入框 30/行高 30/圆角 6）；components 五件（status_badge 唯一 STATUS_LABELS/status_card/feedback/sidebar/topbar）；pages 十页（工作台真实 SQLite 统计卡片+最近任务详情、任务管理时间区间筛选、发送计划只读、群配置分开保存+updated_at、同步页 Key 掩码+模拟标注、发送记录筛选、人工核验存活守卫、节点设置、授权占位禁用、系统设置 ui_settings 持久化+日志/数据库状态）；系统托盘（双击恢复/右键退出走原安全关闭）；closeEvent 前置托盘分支（默认 close_action=exit 走原流程）；repository 追加 dashboard_stats/recent_tasks/search_send_logs 三只读方法；task_group_service 写 updated_at。既有服务/信号/双 QThread runner/关闭超时保护/旧对话框全部保留。
- **test(ui)**（`b20e22537acf0aa04688253a4aa321e87194c067`，+440）：tests/test_ui_framework.py 30 项（导航 5/线程连接不重复 2/首页真实统计 3/Key 安全 4/时间筛选 2/群配置 2/记录与计划 2/核验安全 2/窗口行为 8）。

### 测试记录（真实执行）
- `python -m compileall -q taskpilot tests main.py` → 通过。
- 壳重构先行回归 `tests.test_gui tests.test_api_sync` → 94 项 OK（20.740s）。
- 全量 `python -X utf8 -m unittest discover -s tests -v`（offscreen）→ **Ran 303 tests in 69.286s OK**（core27/reliability37/stability17/gui20/node_rule44/send_safety54/api_sync74/ui_framework30）。完整日志 docs/测试日志_TP-UI-001.md。
- windows 真实平台冒烟 SMOKE_OK（启动/十页切换/最大化还原/1280→1024 缩放/安全关闭）；11 张页面截图 docs/ui_screenshots_0.1.6/（125% DPI 真实渲染）。
- 测试过程问题如实记录：窗口最小宽度被表格撑爆→七表格改 Interactive+固定列宽+顶栏滚动容器；详见测试报告第四节。

### 新增文档
- docs/UI设计规范_TP-UI-001.md（长期界面基准）、docs/测试报告_TP-UI-001.md（五类标注+§9 验收对照）、docs/测试日志_TP-UI-001.md（303 项逐条全文）、docs/文件修改清单_TP-UI-001.md、docs/已知问题与下一步建议_TP-UI-001.md（含已实现/未实现清单+模拟真实对照表）；README/PROJECT_STATE/PR材料_TP-016 增补本轮节。

### 如实记录的限制
- 发送/同步仍为模拟（界面明确标注）；企微登录检测/授权/开机启动/检查更新未实现（禁用或"未接入"）；API Key 加密仍未实现；托盘人工交互/高 DPI 组合/长时间运行未人工验收。

### 删除
- 无文件删除、无测试删除/跳过/放宽（本轮零豁免）。

## 0.1.6 开发测试版（2026-12-22）——TP-016 外部平台任务同步基础模块与 API 任务群配置

基线：0.1.5.1 HEAD `9b0095487477fdea1b084e17da86203a38b9751e`（feature/TP-015-send-safety，**尚未通过审核、未合并 develop**）。新分支 `feature/TP-016-api-sync-foundation` 增量开发，未推倒重写、未换技术栈、未删既有功能与历史数据。**数据库 v5→v6（只增不改不删）**。全量 **273 项 OK**（199 基线 + 74 专项新增）。**完成后仅推送功能分支，不合并 PR，待审核。**

### 新增（P0）
- **feat(sync)**（`6010b532c56d00a9fe7710154182bb160b0f5fc7`）：v6 迁移（tasks 增 title/external_status/external_created_at/external_updated_at/synced_at/sync_error 六列；新表 task_external_meta 十字段快照+脱敏原始报文摘要、sync_status_logs 状态变化日志+索引；补播 api_config/api_task_group_config 默认键，空库与升级库一致）；ExternalTask 十字段标准对象与 task_display_name()；ApiConfigService（URL 校验/Key 掩码 `****（已配置，长度 n）`/持久化/清空/Key 为空禁止真实同步/测试连接永远明确提示"尚未配置真实接口"不伪造成功）。**Key 加密存储未实现（明文保存），Windows 凭据方案仅预留。**
- **feat(task-group)**（`e49eed3e3a3e7e038ae8931bd587ff0ce3851466`）：TaskGroupService——默认群名配置/修改/启停；resolve_group 三态（mapped/unmapped/disabled）；原始群名保留，无映射规则不与企微群名自动等同；mappings 结构预留。
- **feat(sync)**（`00b4dea1326d107045dea64c6fdfe7ae19c13cbe`）：同步引擎七项统计（获取/新增/重复跳过/wxid不匹配/wxid为空/格式错误/失败；非 detailed 模式严格兼容旧四键）；单条失败不丢批、整批异常不清空本地任务、节点修改期间整批安全拒绝、去重、外部快照脱敏入库（剔除 api_key/token 等凭据字段）；ExternalStatusService 五态映射（paused/stopped/cancelled 仅非 sending 落库、completed 终态不覆盖、sending 一律转 needs_review 遵守发送保护、未知状态不执行置 paused 记异常、状态变化写 sync_status_logs）；sync_now 非阻塞互斥+最近同步结果记录。
- **feat(ui)**（`a1dd425289259caa7b1398ae8afc81662585ff5c`）：外部平台配置对话框（Key 密码形式/测试连接/自动同步启停与间隔/最近同步状态）；API 任务群对话框；主任务表追加显示名称（API编号_任务标题）/外部任务ID/同步时间/外部状态 4 列（前 8 列不变）；按外部 ID 查询；自动同步定时器按开关启停；同步提示含七项统计；STATUS_LABELS 增 paused/stopped/completed/cancelled。

### 测试（P1）
- **test(sync)**（`da48871be9b6e4db0f34344e13677de27ab51fe3`）：tests/test_api_sync.py 新增 74 项（API 配置 13/同步引擎 11/节点规则 8/自动同步 5/任务群 8/外部状态 14/迁移兼容 5/展示 3/GUI 7）；test_send_safety 迁移用例版本断言改引用 SCHEMA_VERSION 并增强 v6 列断言（唯一旧测试适配，书面豁免见测试报告第三节）。旧 199 项全保留、无删除/跳过/放宽。

### 如实记录的限制
- **全部同步验证为 MockTaskAdapter 模拟数据**：无真实 API 文档，未发起任何真实请求，不得解读为真实平台已接入。真实字段映射/状态值/分页/鉴权待文档。
- API Key 明文存储（加密未实现）；群名映射管理界面预留；端到端 exactly-once 未实现（沿用 needs_review 兜底）。
- 单节点 wxid 规则与 0.1.5/0.1.5.1 发送安全机制（授权/租约/心跳/fencing/核验存活守卫/节点修改安全取消）零回退。

### 测试记录（真实执行）
- `python -m compileall -q taskpilot tests main.py` → 通过。
- `python -X utf8 -m unittest discover -s tests -v` → **Ran 273 tests in 54.958s OK**（core27/reliability37/stability17/gui20/node_rule44/send_safety54/api_sync74）。
- 专项 `python -X utf8 -m unittest tests.test_api_sync -v` → Ran 74 tests in 11.729s OK。完整日志 docs/测试日志_0.1.6.md。
- windows 原生冒烟通过（标题 0.1.6、主表 12 列、两对话框、安全关闭）；ZIP 解压独立复验见 docs/测试报告_0.1.6.md 与交付记录。
- 测试过程问题如实记录：GUI 测试 tearDown 信号竞态崩溃已修复；两处新测试预期错误与一处恒真断言已修正（见测试报告第四节）。

### 新增文档
- docs/新增功能说明_0.1.6.md（含模拟真实对照表）、docs/测试报告_0.1.6.md（五类标注）、docs/测试日志_0.1.6.md、docs/文件修改清单_0.1.6.md、docs/已知问题与下一步建议_0.1.6.md、docs/PR材料_TP-016.md；数据库迁移与状态机说明追加第八章 v6。

### 删除
- 无文件删除、无测试删除/跳过/放宽（1 处旧迁移版本断言适配并增强，书面豁免）。

## 0.1.5.1 开发测试版（2026-12-22）——TP-015-FIX01 保守执行保护补强

基线：0.1.5 复审修复 HEAD 36e5fea62074f00915752f37b11bbd2cb35de899。分支 `feature/TP-015-send-safety` 继续增量修复。**本轮无数据库结构变更（沿用 v5）**，历史数据零删改。全量 **199 项 OK**（192 基线+7 新增）。**完成后仅提交功能分支，不合并 PR，待审核。**

### 修复（P0-2 执行者生命周期保守化）
- **fix(review)**（61100aeed8e2f8b4f7a3bc705741483de0203ef9）：人工核验存活守卫——confirm_sent/confirm_not_sent 事务内检查执行者存活（lease_alive），存活则拒绝核验（中文错误），状态/租约/执行记录/核验日志全不变；_close_execution 只兜底释放心跳陈旧的失联租约，绝不释放存活租约；send_logs.attempt 改用最近执行记录序号。
- **fix(send)**（7d2111fa023182f36a54d9cab74f8681b916dbd8）：abort_inflight_to_review 删除 force 强制接管路径，只接管已失联执行者；change_node 延长等待后仍有存活租约时**安全取消本次修改**（配置/版本不变、锁释放、明确中文提示）；UI 二次确认文案同步。超时绝不等于发送已停止。

### 补强验证（P0-1/P0-3 上轮已修，本轮补测试）
- **test(reliability)**（993cf7be4564fef555e34c344d717345f0ee254d）：新增 Fix01ConservativeProtectionTests 7 项（存活拒绝核验×2、兜底只释失联租约、长发送超阈值不二次发送、修改锁拒绝零无效记录+改后仅匹配执行、多线程同时修改节点与调度、并发授权序号互不相同）；多轮核验用例强化 retry_count 不变+历史 attempt 序列断言；旧 force 接管用例按任务书新语义改写为安全取消用例（豁免理由见测试报告第五节）。

### 如实记录的限制
- 模拟发送无法物理确认执行者已停止→保守阻断：无法确认时保持 needs_review+执行保护，不自动重发、核验不绕过、修改不强制接管。**不声称 exactly-once。**

### 测试记录（真实执行）
- `python -m compileall -q taskpilot tests main.py` → 通过。
- `python -X utf8 -m unittest discover -s tests -v` → **Ran 199 tests in 38.490s OK**（core27/reliability37/stability17/gui20/node_rule44/send_safety54）。
- 专项 `discover -p test_send_safety.py` → Ran 54 tests OK。完整日志 docs/测试日志_0.1.5.1.md。
- ZIP 解压独立复验与原生冒烟见 docs/测试报告_0.1.5.1.md 第九节。

### 新增文档
- docs/修复说明_0.1.5.1.md（含真实/模拟对照表）、docs/测试报告_0.1.5.1.md（五类验证状态标注）、docs/测试日志_0.1.5.1.md、docs/文件修改清单_0.1.5.1.md、docs/已知问题与下一步建议_0.1.5.1.md。

### 删除
- 无文件删除、无测试删除/跳过/放宽（1 项旧用例按任务书新语义改写，书面豁免）。

## 0.1.5 开发测试版（2026-12-22）——发送安全与可靠性加固

基线：0.1.4（基准 Commit 416a998b98e615aae3d445cf7daaac724c08a5e4）。分支 `feature/TP-015-send-safety`，增量开发，未推倒重写、未换技术栈（Python/PySide6/SQLite）、未删既有功能与历史数据、未改授权规则。**数据库 v3→v4→v5（只增不改不删）**。首轮 182 项测试全部通过（旧 145 项全保留，其中 4 处与 needs_review 新语义根本矛盾的断言按书面豁免改写；新增 37 项）；**复审修复轮后全量 192 项 OK**（新增 10 项）。**第五次审核三个 P0 已修复，待第六次复审，未认定正式通过版本，不得提前合并。** 最终原则：宁可让不确定任务等待人工核验，也不冒险重复发送。

### 复审修复轮（2026-12-22，第五次审核三个 P0）
- **fix(send) P0-1**（1a927e6ae8e54e8713822a1f5c046d4f451918fb）：执行序号改为 authorize 事务内 `MAX(attempt)+1` 独立分配，与 retry_count 解耦；人工确认未发送重新入队后不再撞 UNIQUE(task_id,attempt)，任务可再次授权发送；首次执行序号恒为 1。新增首次执行与多轮核验递增测试。
- **fix(send) P0-2**（6f67b28a6930646807e76f22653efd14a63b8efe）：租约心跳（send_leases 增 heartbeat_at/fence_token，**v4→v5 迁移只增列+活跃租约心跳回填**）；发送期间 daemon 心跳线程续租（默认 5 秒）；recover_stale/节点修改接管前 lease_alive 存活确认——**存活不接管**；接管时 rotate_fence 轮换隔离令牌，旧执行者心跳/finalize/释放三处条件校验全部失效（迟到完成无法改写状态、不误释新租约）；节点修改延长等待后 force 强制接管转 needs_review。新增 HeartbeatFencingTests 7 项。
- **fix(scheduler) P0-3**（06cb70894dfedef1a41728095274a18c6a1886aa）：已认领但 authorize 因节点修改锁拒绝时，release_claim_to_pending 条件 UPDATE 安全恢复 pending（不计失败、写日志），修改完成后正常调度恢复；其他授权拒绝仍 failed。新增真实改节点全流程测试。
- 复审轮全量回归：**Ran 192 tests in 37.376s OK**（core27/reliability37/stability17/gui20/node_rule44/send_safety47）；compileall 通过。文档同步更新（测试报告第九节、测试日志复审轮、PR 材料 HEAD 与提交清单、迁移说明 v5 章节等）。

### 新增（P0）
- **统一发送授权服务**（`taskpilot/services/send_authorization.py` 新建）：authorize 单事务（修改锁检查→节点快照 wxid+version→精确匹配→唯一执行记录→发送租约）；mark_sending；release_abandoned/release_task_inflight；wait_leases_drained（默认 10 秒）；abort_inflight_to_review；cleanup_stale_lock。消除 0.1.4 GuardedSender 校验后节点恰变更的残余竞态。
- **v4 迁移与幂等基础**（`database.py`/`migrations.py`）：tasks.review_reason、send_logs.execution_id/external_task_id 三列；send_executions（UNIQUE(task_id,attempt)+在途部分唯一索引，idempotency_key=external_task_id#attempt，节点快照）、send_leases（released_at IS NULL=活跃）、review_logs 三表；node_config 补 version；external_task_id 仅回填空值；v0/v3 旧库零丢失、幂等可重跑、故障注入全回滚。
- **needs_review 状态与人工核验服务**（`taskpilot/services/review_service.py` 新建）：超时恢复/发送器异常/节点修改等待超时一律转 needs_review（非 failed、非终态、不被调度领取、不自动重发）；confirm_sent→simulated、confirm_not_sent→pending（保留 retry_count）；原因必填；条件 UPDATE 防并发；同事务写 send_logs+review_logs+执行记录终态+残留租约 closed_by_review。
- **真实适配器幂等接口设计**（`sender.py`）：IdempotentSenderAdapter ABC（send_with_key）。**仅接口设计，未实现端到端 exactly-once**。
- **人工核验界面**（`main_window.py`）：主窗口"待核验任务"入口；ReviewDialog 8 列（任务ID/外部任务ID/节点wxid/群名称/计划发送时间/最近执行时间/最后错误或不确定原因/核验状态）+确认已发送/确认未发送并重新入队/查看执行日志，二次确认默认 No+原因必填；ExecutionLogDialog 9 列执行记录+5 列核验记录；STATUS_LABELS 增"待人工核验"。
- `tests/test_send_safety.py`：37 项新增（v4 迁移零丢失×3、授权幂等×7、节点修改并发×7、发送异常释租×2、崩溃恢复×3、核验闭环×6、多线程+多进程并发×2、offscreen 核验 GUI×7）。

### 修改（P0）
- `taskpilot/repository.py`：finalize_task/recover_stale_task 增可选参数（execution_id/execution_status/lease_id/lease_reason/review_reason），同事务联动执行记录与租约；不传保持旧行为。新增 list_executions/latest_execution/latest_execution_time/active_lease_count/list_review_logs。
- `taskpilot/services/node_service.py`：get_node 返回 version；configure/confirm_pending 受修改锁与版本保护；change_node 三段式（抢锁→等在途排空→超时转核验→条件 UPDATE 写新配置 version+1+清扫+删锁，异常兜底删锁）；不删历史任务与日志。
- `taskpilot/services/scheduler.py`：recover_stale 一律 needs_review（retry_increment=False）+cleanup_stale_lock；run_due 接入统一授权（授权失败→failed、发送器异常→needs_review、finalize 联动执行/租约、凭据失效 release_abandoned）。
- **旧测试适配（不删除、不跳过）**：test_reliability RecoveryTests 三用例改名并按 needs_review 语义改写、test_stability:188 断言改写（豁免 A 类共 4 处，理由见测试报告）；test_node_rule 链式迁移断言改 SCHEMA_VERSION（数据适配）。其余 141 项原样通过。
- `taskpilot/config.py`：APP_VERSION → 0.1.5。
- `README.md`、`TASKPILOT_PROJECT_STATE.md`：更新为 0.1.5。
- `docs/数据库迁移与状态机说明.md`：追加"五、0.1.5 修订（v3→v4）"。

### 新增文档
- `docs/新增功能说明_0.1.5.md`（含模拟真实对照表）、`docs/文件修改清单_0.1.5.md`、`docs/测试报告_0.1.5.md`、`docs/测试日志_0.1.5.md`（182 项原始输出全文）、`docs/已知问题与下一步建议_0.1.5.md`。

### 删除
- 无文件删除。node_service._write_config（无调用方内部死代码）移除，行为由 change_node 事务 B 覆盖。

### 数据库说明
- v3→v4 只增不改不删：3 新列+3 新表+索引；旧行新列取默认/回填空值；历史任务、日志、账号、设置零丢失（逐行比对测试）；旧程序对 v4 库拒绝打开（保护）。

### 测试记录（真实执行）
- 环境：Windows 10（19045），Python 3.14.6，PySide6_Essentials 6.12.1 + shiboken6 6.12.1。
- 全量：`python -X utf8 -m unittest discover -s tests -v` → **Ran 182 tests in 36.265s OK（182 通过/0 失败/0 错误/0 跳过）**。
- 编译：`python -m compileall -q taskpilot tests main.py` → 通过。
- windows 原生平台冒烟：标题"TaskPilot - 开发测试版 0.1.5"、正常关闭（SMOKE OK）。
- ZIP 解压复验：独立临时目录解压后全量 **Ran 182 tests in 33.056s OK**（见测试报告第六节）。
- 未验证：人工桌面交互；真实企微发送与真实 API（能力不存在）；端到端 exactly-once（未实现）。

### Git（完整 Commit ID）
- a8680908686bf1efdcc5984ef1c76156987ec254 feat(db)
- 7ef729969122defaba64f692f6d8f95f7189c526 feat(send)
- 63c0bf7a23f31e065d2ea93109934d8f78b24a65 feat(review)
- 9049c4a3f44d0755b05314f7038343a92630fbf3 feat(ui)
- 430c6750d5a48852234d775284d91aaff954a761 test(reliability)
- 328078de7ad989fb7e0ca606d0099ea9b601f323 build(docs): 版本收口 0.1.5 与交付文档
- 07147cd33eaac8de1b870cd2bdfd73c58f9edbaa docs(pr): TP-015 合并请求材料
- 37430ea33a647e9b5ea20e93dfb8f7452656cea8 docs(pr): 补全收口与材料提交号引用
- dfcc865cd4a7bc24c146890f23c43a3a45844341 docs(test): 补记 ZIP 解压复验结果（182 项 OK）
- 1a927e6ae8e54e8713822a1f5c046d4f451918fb fix(send): 执行序号独立递增（复审P0-1）
- 6f67b28a6930646807e76f22653efd14a63b8efe fix(send): 心跳+存活确认+fencing，v5迁移（复审P0-2）
- 06cb70894dfedef1a41728095274a18c6a1886aa fix(scheduler): 修改期间安全回队pending（复审P0-3）
- 其后为复审轮文档收口提交，以远程分支最新 HEAD 为准。

## 0.1.4 开发测试版（2026-12-22）——单机单节点 wxid 规则落地

基线：TaskPilot_开发测试版_0.1.3 完整源码。增量开发，未推倒重写、未换技术栈（Python/PySide6/SQLite）、未删既有功能与历史数据、未改授权规则。**数据库 v2→v3 为纯 DML 迁移（无 DDL）**。145 项测试全部通过（旧 98 项全部保留，其中与新规则根本矛盾的断言按书面豁免改写，详见测试报告豁免表；新增 47 项）。**待 ChatGPT 第四次审核，未认定正式通过版本。**

### 新增（P0）
- **唯一节点配置服务**（`taskpilot/services/node_service.py` 新建）：NodeService 管理 `app_settings` 单键 `node_config`（JSON：wxid/state/configured_at）；state ∈ unconfigured/configured/pending_confirm；configure 条件 UPDATE 防并发重复配置；change_node 单事务写配置+变更日志并清扫不匹配未完成任务；confirm_pending 同事务选定节点+其余账号停用保留；pending 期间拒绝一切配置写操作；禁止停用当前节点；normalize_wxid 仅 strip 首尾空格，匹配为字符串精确全等。
- **v3 迁移**（`taskpilot/migrations.py`）：SCHEMA_VERSION=3；`_migrate_2_to_3` 按 wx_accounts 行数三分支（0→未配置；1→自动迁移保留 wxid/名称/备注+日志；多→待确认不擅选不删）；seed_node_config 幂等（键存在不覆盖）；全新空库建表后补播 unconfigured；迁移与变更日志写 `node_change_log`（时间/前后 wxid/操作/结果，无凭据）。**无任何 DDL 变更**。
- **发送最后守卫**（`taskpilot/services/sender.py`）：GuardedSender(inner, node_service) 包装器，send 前再验节点匹配/非空/已配置，拒绝返回 SendResult(False, "[发送守卫拒绝] …", retryable=False)（不进重试循环）；MockWeComSender 增加 calls 调用记录（供测试断言"未发送"）。
- `tests/test_node_rule.py`：44 项新增测试——MigrationV3×7（三分支/幂等/空库/回滚注入/历史数据零丢失）、NodeConfig×7（配置/拒绝第二节点/并发配置/持久化重启/变更日志）、SyncFilter×10（T04–T07/NULL/纯空格/大小写/未配置/待确认/并发同步过滤）、TaskServiceGuard×6（T08/T17/手动创建/update）、SchedulerGuard×7（T01/T09–T12/认领后再验/终态不循环）、GuardedSenderTest×3（T18/空 wxid/未配置直调）、NodeChangeSafety×3（T13/清扫不碰 sending/变更日志）、MultiProcessRegression×1（subprocess 认领回归）。

### 修改（P0）
- `taskpilot/services/sync_service.py`：import_tasks 节点过滤（精确匹配；空/NULL/纯空格拒绝；未配置/待确认拒绝导入可执行任务）；统计恒含 `inserted/skipped/skipped_wxid_mismatch/skipped_wxid_empty` 四键，detailed 另含 failed/errors/simulated；raw_wxid None 归一为 ""；sync_now 失败路径补齐新统计键。
- `taskpilot/services/task_service.py`：add/update 增加节点 wxid 校验（手动创建同规则；update 的 sending 保护检查仍在前）；构造函数增 node_service 可选参数。
- `taskpilot/services/scheduler.py`：run_due 入口节点门控（未配置/待确认返回 []）；认领后 send 前 validate_task_wxid 再验，失败 finalize failed 不增重试；**删除空 wxid 兼容放行分支**；默认 sender 组装改 GuardedSender(MockWeComSender(), node)；构造函数增 node_service 可选参数。
- `taskpilot/services/account_service.py`：match_for_task 空 wxid 由兼容放行改为明确拒绝；"未注册"/"停用"错误文案保留。
- `taskpilot/ui/main_window.py`：AccountDialog/AccountEditDialog 替换为 NodeEditDialog/NodeConfigDialog（节点信息卡/待确认单选表/档案六列两态/配置/修改二次确认/修改信息/确认选定/档案启停）；MainWindow 统一 node_service 贯穿任务服务/调度/同步；按钮改"节点配置"；状态栏节点三态提示；启动检查未配置/待确认弹提示；同步结果文案含 wxid 不匹配/为空计数；修复 change_node 关键字传参与服务签名不符的缺陷。closeEvent 线程保护未动。
- `taskpilot/config.py`：APP_VERSION → 0.1.4。
- **旧测试适配（不删除、不跳过任何测试）**：test_reliability/test_stability/test_core/test_gui 的夹具统一配置节点+任务默认节点 wxid（数据适配，断言保留）；3 处根本矛盾断言改写（空 wxid 放行×2 → 拒绝；多账号界面类 → 单节点界面类）；1 处措辞适配（"未注册"→"不一致"，校验顺序变化）；3 处同步统计精确字典断言补新键。**逐条豁免理由见 `docs/测试报告_0.1.4.md` 与 `docs/文件清单_0.1.4.md`，不伪称旧测试零改动。**
- `README.md`、`TASKPILOT_PROJECT_STATE.md`：同步更新为 0.1.4。
- `docs/数据库迁移与状态机说明.md`：文末追加"0.1.4 修订"节（v3 纯 DML 三分支迁移、五层校验链、清扫与 sending 保护）。

### 新增文档
- `docs/测试报告_0.1.4.md`、`docs/文件清单_0.1.4.md`、`docs/已知问题与下一步建议_0.1.4.md`。

### 删除
- 无文件删除。`AccountDialog/AccountEditDialog` 两个类被 NodeConfigDialog/NodeEditDialog 替代（多账号管理界面按任务书 P0-07 要求改造为单节点配置界面；wx_accounts 数据层与档案显示能力保留）。

### 数据库说明
- **无 DDL 变更**；v2→v3 纯 DML：app_settings 写入 `node_config` 与 `node_change_log` 两键。wx_accounts 表原样保留（节点信息载体+历史档案），不删任何行。迁移幂等、失败全回滚（触发器注入测试）；v0/v1 旧库先按原路径升 v2 再升 v3。

### 测试记录（真实执行）
- 环境：Windows 10（19045），Python 3.14.6，PySide6_Essentials 6.12.1 + shiboken6 6.12.1。
- 全量：`python -X utf8 -m unittest discover -s tests -v` → **Ran 145 tests in 26.802s OK（145 通过/0 失败/0 错误/0 跳过）**。
- 编译：`python -m compileall -q taskpilot tests main.py` → 通过。
- GUI 单跑（offscreen）：Ran 20 tests OK；windows 原生平台冒烟通过（窗口显示/未配置提示/关闭收尾）。
- ZIP 解压复验：全量 145 项再次通过（见测试报告）。
- 未验证：人工桌面交互；真实企微发送与真实 API（能力不存在）。

## 0.1.3 开发测试版（2026-12-21）——稳定性修复与界面验收

基线：TaskPilot_开发测试版_0.1.2 完整源码。以修复和完善为主，未推倒重写、未换技术栈（Python/PySide6/SQLite）、未删既有功能、未改授权规则。**本轮无 DDL 变更（沿用 schema v2）**。64 项旧测试原样未改全部通过。**待 ChatGPT 第三次审核，未认定正式通过版本。**

### 修复（P0）
- **并发导入 UNIQUE 异常**（`taskpilot/repository.py`、`taskpilot/services/sync_service.py`、`taskpilot/services/task_service.py`）：create 改 `INSERT ... ON CONFLICT(external_task_id) DO NOTHING`，冲突 rowcount=0 返回 None（只豁免该唯一约束，NOT NULL 等其他约束错误仍抛出）；sync_service 对 None 计 skipped 并捕获 sqlite3.IntegrityError 兜底计 skipped，导入结果结构不变；task_service.add 对 None 抛明确错误。8 线程并发测试：worker 异常收集传回主线程断言为空、恰 1 新增 7 跳过、库中仅 1 条。
- **账号表格条件表达式错误**（`taskpilot/ui/main_window.py`）：`("启用" if row["enabled"] else "停用") if key=="enabled" else str(row[key] or "")`（原表达式优先级错误导致非 enabled 列显示异常）。六列（ID/wxid/显示名/状态/备注/实例标签）×启用/停用两态逐单元格 GUI 实测。
- **后台线程退出机制**（`taskpilot/workers.py`、`taskpilot/ui/main_window.py`）：worker 加 `_stopping` 标志与 `request_stop` 槽（置位后 run_once 直接返回）；BackgroundRunner.stop 先经 QMetaObject.invokeMethod（QueuedConnection）置标志再 quit()+wait()；closeEvent 重写：停全部定时器→置停止标志→quit+wait(2000)；**超时 event.ignore() 保持窗口不销毁 + 明确警告 + 1 秒间隔定时重试收尾（上限 3 次，超限停止重试并保持窗口）**；绝不 terminate、绝不带运行线程销毁 QThread。正常退出/超时保护/重试上限均有测试。方案见 `docs/线程生命周期管理说明_0.1.3.md`。
- **恢复状态与日志原子化**（`taskpilot/repository.py`、`taskpilot/services/scheduler.py`）：recover_stale_task 加可选参 `log_detail=None`，传入时凭据条件校验 + 状态/重试次数/下次重试时间更新 + 清凭据 + INSERT send_logs（attempt=恢复前 retry_count+1）**同一事务全成全回滚**；scheduler.recover_stale 删除独立 add_send_log 调用改传 log_detail。不传参的旧调用不写日志（0.1.2 兼容，旧测试原样通过）。触发器 RAISE(ABORT) 故障注入测试：状态/凭据/重试全部回滚、零日志，无"状态改了日志缺"。

### 新增（P1 保护与测试）
- **sending 任务编辑/删除保护**：repository.update/delete 加 `AND status!='sending'` 返回 bool；task_service 对 False 抛中文"任务正在执行中"错误；UI edit_task/delete_task 打开前检查 + 保存前重读最新 DB 行回填 status/source/external_task_id（防对话框期间被认领/完成的状态覆盖竞态）；明确中文提示。数据层 + GUI 测试覆盖。
- `tests/test_stability.py`：17 项（8 线程并发导入、约束豁免边界、IntegrityError 兜底、恢复故障注入×3、sending 保护×5、subprocess 双进程认领×2、重试参数化 0/1/3 + 末次成功）。
- `tests/_claim_worker.py`：subprocess 多进程认领辅助脚本（ready 目录同步，两个独立 Python 进程连接同一 SQLite 文件）。
- `tests/test_gui.py`：17 项 offscreen GUI 测试（账号表格六列两态、账号增改启停、主窗口启动、任务增删改、sending 拦截与竞态回填、搜索筛选、设置保存、手动同步结果、后台调度不冻结、正常/超时/重试上限退出、停止标志拦截）。
- `docs/测试报告_0.1.3.md`、`docs/文件清单_0.1.3.md`、`docs/线程生命周期管理说明_0.1.3.md`、`docs/已知问题与下一步建议_0.1.3.md`。

### 修改
- `taskpilot/config.py`：APP_VERSION → 0.1.3。
- `taskpilot/ui/main_window.py`：SettingsDialog 重试提示改"总执行次数 = 1 + 重试次数（不含首次执行）"，与代码/文档定义一致。
- `README.md`、`TASKPILOT_PROJECT_STATE.md`、`CHANGELOG.md`：同步更新。
- `docs/数据库迁移与状态机说明.md`：文末追加"0.1.3 修订"节（恢复原子化、sending 保护、重试语义、无 DDL 变更）。

### 数据库说明
- **无任何 DDL 变更**，结构版本沿用 2；无新迁移脚本需求。并发去重要用既有 UNIQUE 约束（ON CONFLICT 语法），恢复原子化用既有表同事务写入。v0/v1 旧库迁移行为与 0.1.2 完全一致（旧测试原样通过）。

### 功能真实性清单
| 功能 | 真实性 |
|---|---|
| 并发导入原子去重 | 真实完成（8 线程并发测试，异常传主线程） |
| 账号表格六列两态显示 | 真实完成（offscreen 逐单元格实测） |
| 线程退出保护（停止标志/超时/重试收尾） | 真实完成（正常/超时/上限测试 + windows 平台冒烟） |
| 恢复状态+日志同事务 | 真实完成（故障注入全回滚测试） |
| sending 编辑/删除保护 | 真实完成（数据层+GUI 测试） |
| 多进程防重复认领 | 真实完成（subprocess 独立进程实测，零重复日志） |
| 重试语义（总执行=1+n） | 真实完成（0/1/3 参数化测试） |
| GUI 界面 | offscreen 17 项测试通过 + windows 平台冒烟通过；**人工桌面交互未验证** |
| 任务同步 | **模拟**（MockTaskAdapter；真实 API 未接入） |
| 企业微信发送 | **模拟**（MockWeComSender） |
| 执行中主动中断 | **未实现**（仅认领超时检测恢复） |
| 一机一码授权/离线 7 天 | **占位**（本轮未改） |
| EXE 打包 | 未实现 |

### 测试记录（真实执行）
- 环境：Windows 10（19045），Python 3.14.6，PySide6_Essentials 6.12.1 + shiboken6 6.12.1（本轮安装，whl sha256 与官方索引一致）。
- 基线回归（修改前）：`python -X utf8 -m unittest discover -s tests` → Ran 64 tests OK。
- 编译检查：`python -m compileall -q taskpilot tests main.py` → 通过。
- 最终全量：`python -X utf8 -m unittest discover -s tests` → **Ran 98 tests in 15.214s OK（98 通过 / 0 失败 / 0 错误 / 0 跳过；含 64 项旧测试原样通过）**。
- GUI 单独：`QT_QPA_PLATFORM=offscreen python -X utf8 -m unittest discover -s tests -p "test_gui.py" -v` → Ran 17 tests OK。
- windows 平台冒烟：主窗口显示 True、close() True、两线程 isFinished、退出码 0。
- 未验证：人工桌面交互（鼠标/真实模态对话框/渲染效果）；真实企微发送与真实 API（不存在该能力）。
- 完整明细见 `docs/测试报告_0.1.3.md`。

### 变更文件清单
- 新增：`tests/test_stability.py`、`tests/_claim_worker.py`、`tests/test_gui.py`、`docs/测试报告_0.1.3.md`、`docs/文件清单_0.1.3.md`、`docs/线程生命周期管理说明_0.1.3.md`、`docs/已知问题与下一步建议_0.1.3.md`
- 修改：`taskpilot/repository.py`、`taskpilot/services/sync_service.py`、`taskpilot/services/task_service.py`、`taskpilot/services/scheduler.py`、`taskpilot/ui/main_window.py`、`taskpilot/workers.py`、`taskpilot/config.py`、`README.md`、`TASKPILOT_PROJECT_STATE.md`、`CHANGELOG.md`、`docs/数据库迁移与状态机说明.md`
- 删除：无（`tests/test_core.py` 27 项与 `tests/test_reliability.py` 37 项原样保留未改动）

## 0.1.2 开发测试版（2026-12-21）

基线：TaskPilot_开发测试版_0.1.1 完整源码。增量开发，未推倒重写、未换技术栈（Python/PySide6/SQLite）、未删既有功能、未改授权规则。任务书明确授权本轮新增数据库字段与状态值（附迁移方案）。**待 ChatGPT 第二次审核，未认定正式通过版本。**

### 新增
- `taskpilot/services/account_service.py`：wxid 账号管理（AccountRepository/AccountService：增改/启停/列表/唯一校验；match_for_task 任务匹配——未注册/停用明确报错，空 wxid 兼容放行并标注，绝不静默错配）。
- `taskpilot/workers.py`：后台执行（SchedulerWorker/SyncWorker + BackgroundRunner；QThread + moveToThread，Signal/Slot 队列通信，busy 防重叠，quit()+wait(2000) 安全停止）。
- `tests/test_reliability.py`：本轮新增 37 个测试（并发认领、多实例防重、崩溃恢复、状态流转、重试与上限、账号增改/匹配/停用、同步防重、v0/v1 迁移保留、筛选、配置）。
- `docs/数据库迁移与状态机说明.md`、`docs/测试报告_0.1.2.md`、`docs/文件清单_0.1.2.md`、`docs/已知问题与下一步建议_0.1.2.md`。
- `TaskRepository` 新增（只增不改）：`claim_task`（原子认领）、`finalize_task`（终态+日志同事务、凭据条件）、`stale_sending`/`recover_stale_task`（超时恢复）、`retry_ready_tasks`、`search_tasks`（状态/群名/wxid 筛选，LIKE 转义）。
- `SettingsService` 新增：`get/set_max_retries`（默认 3，0–10；**无设置时按 0 兼容旧语义**）、`get_retry_backoff`（默认 60s）、`get_claim_timeout`（默认 300s）、`ensure_app_defaults`（启动写默认，不覆盖用户设置）。
- `SendResult.retryable: bool = True` 字段（默认值不破坏既有构造）；`WxAccount` 数据类。
- 界面：账号管理对话框（列表/添加/修改/启停）、状态筛选下拉（中文）、群名称与 wxid 搜索框、发送日志对话框（含 attempt）、同步与重试设置对话框、同步/调度运行状态提示、任务表新增"重试次数"列。

### 修改
- `taskpilot/migrations.py`：SCHEMA_VERSION → 2；登记 v1→v2 迁移（tasks 增 retry_count/next_retry_at/last_error/claimed_at，send_logs 增 attempt，新表 wx_accounts，新索引 idx_tasks_retry）；**修复 v0 分支 bug**（旧库先置 1 再逐级迁移，原先直接置当前版本会跳过迁移）；迁移逐条 execute（避免 executescript 隐式提交破坏事务）；幂等可重跑。
- `taskpilot/database.py`：SCHEMA 更新为 v2 全结构；connect 加 timeout=5.0 + PRAGMA busy_timeout=5000（多线程/多实例写锁等待）。
- `taskpilot/services/scheduler.py`：run_due 重写为状态机流程（恢复扫描→候选扫描→原子认领→账号匹配→模拟发送→终态事务）；新增 recover_stale；构造注入 account_service/settings（默认自动创建，旧签名兼容）；outcomes 增加 status 键（既有键保留）。
- `taskpilot/services/sender.py`：空群名/消息失败标 retryable=False（不可重试错误）。
- `taskpilot/services/task_service.py`：新增 search 筛选入口。
- `taskpilot/ui/main_window.py`：调度与同步改为后台线程执行（QTimer 只发触发信号，结果经队列信号回 GUI）；closeEvent 停定时器→线程 quit+wait；六项界面改进；状态中文映射。
- `taskpilot/app.py`：启动调用 ensure_app_defaults。
- `taskpilot/config.py`：APP_VERSION → 0.1.2。
- README.md / TASKPILOT_PROJECT_STATE.md：同步更新。

### 数据库说明（v1 → v2）
- tasks 增列：`retry_count INTEGER NOT NULL DEFAULT 0`、`next_retry_at TEXT`、`last_error TEXT`、`claimed_at TEXT`；send_logs 增列：`attempt INTEGER`；新表 `wx_accounts`（wxid UNIQUE NOT NULL、display_name、enabled、note、instance_tag、created_at、updated_at）；新索引 `idx_tasks_retry(status,next_retry_at)`。
- 全部为增量 DDL（ALTER ADD COLUMN / CREATE TABLE IF NOT EXISTS），不删改既有列与数据；v0/v1 旧库自动逐级迁移，任务/日志/设置原样保留（测试覆盖）；旧 failed 行保持终态不自动重排。
- 状态值新增 `sending`、`retry_wait`；既有 pending/simulated/failed 语义不变。
- 详见 `docs/数据库迁移与状态机说明.md`。

### 功能真实性清单
| 功能 | 真实性 |
|---|---|
| 原子认领/多实例防重/终态事务/崩溃恢复 | 真实完成（多线程并发与崩溃模拟已测试；发送侧为模拟） |
| 失败重试/次数上限/退避 | 真实完成（已测试） |
| wxid 账号信息管理与匹配 | 真实完成（已测试）；**不代表真实企微多账号切换** |
| 后台线程（QThread/信号） | 代码已实现；**GUI 实机未验证（无 PySide6）**；服务层并发安全已测试 |
| 任务同步 | **模拟**（MockTaskAdapter；真实 API 未接入） |
| 企业微信发送 | **模拟**（MockWeComSender） |
| 执行中主动中断 | **未实现**（仅认领超时检测恢复，文档如实声明） |
| 一机一码授权/离线 7 天 | **占位**（本轮未改） |
| EXE 打包 | 未实现 |

### 测试记录（真实执行）
- 环境：Windows 10（19045），Python 3.14.6，未安装 PySide6。
- 编译检查：`python -m compileall -q taskpilot tests main.py` → 通过。
- 单元测试：`python -X utf8 -m unittest discover -s tests -v` → **Ran 64 tests, OK（64 通过 / 0 失败；含 0.1.1 原 27 项原样通过）**。
- 完整明细见 `docs/测试报告_0.1.2.md`。
- 未验证：GUI 实机启动/交互/线程信号（无 PySide6）；真实企微发送与真实 API（不存在该能力）。

### 已知限制（摘要，详见 docs/已知问题与下一步建议_0.1.2.md）
- at-least-once：发送成功后、终态提交前崩溃仍可能重发（模拟无害，真实发送前须幂等确认）。
- 认领超时阈值须大于真实发送最大耗时，否则误接管存活实例任务。
- GUI/QThread 行为未实机验证。

### 变更文件清单
- 新增：`taskpilot/services/account_service.py`、`taskpilot/workers.py`、`tests/test_reliability.py`、`docs/数据库迁移与状态机说明.md`、`docs/测试报告_0.1.2.md`、`docs/文件清单_0.1.2.md`、`docs/已知问题与下一步建议_0.1.2.md`
- 修改：`taskpilot/migrations.py`、`taskpilot/database.py`、`taskpilot/repository.py`、`taskpilot/models.py`、`taskpilot/config.py`、`taskpilot/app.py`、`taskpilot/services/scheduler.py`、`taskpilot/services/sender.py`、`taskpilot/services/settings_service.py`、`taskpilot/services/task_service.py`、`taskpilot/ui/main_window.py`、`README.md`、`TASKPILOT_PROJECT_STATE.md`、`CHANGELOG.md`
- 删除：无（`tests/test_core.py` 27 项原样保留未改动）

## 0.1.1 开发测试版（2026-12-21）

基线：用户提供的 TaskPilot_开发测试版_0.1.0 完整源码。本轮未改核心数据库字段、状态定义、模块接口签名与授权规则；未删除任何既有功能。

### 新增
- `taskpilot/migrations.py`：schema 版本化（PRAGMA user_version=1）、0.1.0 旧库识别升级（数据保留）、未来版本拒绝打开、幂等、未来迁移扩展点。
- `taskpilot/logutil.py`：统一日志初始化（RotatingFileHandler，数据目录 logs/taskpilot.log，1MB×3 滚动；只记 ID/状态/错误类别）。
- `taskpilot/services/settings_service.py`：同步间隔设置（app_settings 存储，默认 30 秒，5–3600 秒钳制，非法值回退默认）。
- `SyncService` 适配器体系：`TaskSourceAdapter` 抽象接口、`SyncErrorKind`（network/auth/server/format/duplicate）、`SyncError`、`MockTaskAdapter` 模拟数据源；`import_tasks(records, detailed=True)` 返回 failed 计数与逐条失败原因。
- `TaskRepository` 新增方法（只增不改）：`add_send_log`、`list_send_logs`、`get_setting`、`set_setting`、`set_status_if_pending`（条件更新防重复执行）。
- `Database.transaction()` 事务上下文（提交/回滚/关闭）。
- 界面：手动"模拟同步"按钮、调度 QTimer（5 秒）、自动模拟同步 QTimer（可配置间隔）、模拟警示文案更新。
- 测试：新增 22 个用例（迁移四态与数据保留、时间边界与畸形拒绝、调度幂等/失败路径/条件更新、编辑保状态、适配器错误分类/坏数据/占位语义、间隔钳制、连接关闭）。

### 修改
- `database.py` / `repository.py` / `scheduler.py`：全部数据库访问改用事务上下文，修复 0.1.0 连接泄漏（sqlite3 的 with 只提交不关闭）。
- `scheduler.py`：时间比较改为 naive 本地时间 `%Y-%m-%dT%H:%M:%S`（与 UI 存储一致，修复带时区偏移字符串比较不可靠问题）；加 `_running` 防重入守卫；先条件置状态成功才写日志（防重复日志）；日志改走 `repo.add_send_log`（服务层不再直连数据库）。
- `sync_service.py`：导入校验归一 `scheduled_at`（接受空格分隔格式，拒绝时区偏移/畸形值）；缺外部 ID/缺必填/重复仍计入 skipped（与 0.1.0 返回结构完全兼容）；`sync_now()` 未配置适配器时保持占位异常语义。
- `ui/main_window.py`：`TaskDialog` 编辑时回填原 status/source/external_task_id/id（修复编辑把已处理任务重置为 pending 的缺陷）；窗口标题版本号取自 config。
- `app.py`：启动时初始化日志；数据库版本不受支持时弹窗提示并退出（返回码 3）。
- `config.py`：APP_VERSION → 0.1.1。
- `tests/test_core.py`：保留原 5 个用例不变，追加 22 个。
- README.md / TASKPILOT_PROJECT_STATE.md：同步更新。

### 修复
- SQLite 连接泄漏（含 `Database.initialize`）。
- 编辑任务重置状态导致将来可能重复发送。
- 调度时间比较混用带时区偏移字符串与 naive 存储格式。
- 调度器重复触发可能重复发送/重复写日志（条件更新 + 防重入）。

### 数据库说明
- 结构版本：1。**无任何 DDL 变更**，三表结构与 0.1.0 完全一致。
- 迁移方式：打开时自动识别——空库建表置版本；旧库（user_version=0 且有 tasks 表）仅补版本标记，任务与日志原样保留；已置位库幂等跳过；高于支持版本拒绝打开且不修改。
- 回滚/恢复：本版本未改结构，0.1.0 程序仍可直接读写同一库（user_version 元数据不影响旧程序）；无需数据回滚。
- 数据风险：无删改数据路径；升级测试已验证旧库任务与日志保留。

### 功能真实性清单
| 功能 | 真实性 |
|---|---|
| SQLite 持久化/CRUD/去重/日志/设置 | 真实完成（已测试） |
| schema 版本化与旧库兼容 | 真实完成（已测试） |
| 时间校验归一 | 真实完成（已测试） |
| 调度扫描/防重复/到期执行 | 真实完成（逻辑已测试；GUI 定时器驱动未实机验收） |
| 任务同步 | **模拟**（MockTaskAdapter 示例数据；真实 API 未接入） |
| 企业微信发送 | **模拟**（MockWeComSender，不触碰真实企微） |
| 一机一码授权/离线 7 天 | **占位**（接口骨架，无保护能力） |
| wxid 账号映射 | 未实现 |
| 失败重试/崩溃恢复/后台常驻 | 未实现 |
| EXE 打包 | 未实现 |

### 测试记录（真实执行）
- 环境：Windows 10（19045），Python 3.14.6，未安装 PySide6。
- 编译检查：`python -m compileall -q taskpilot tests main.py` → 通过（COMPILE_OK）。
- 单元测试：`python -m unittest discover -s tests -v` → **Ran 27 tests, OK（27 通过 / 0 失败）**。
- 未覆盖/未验证：Windows GUI 实机启动与交互（开发机无 PySide6，**未验证**）；真实企微发送（不存在该能力）；真实 API 连通（不存在该能力）；授权校验（占位）。

### 已知限制
- 发送与置状态之间崩溃会重发（Mock 无害，接真实发送前须解决）。
- created_at/updated_at（UTC）与 scheduled_at（本地时间）语义并存（遗留结构，改动需审批）。
- 程序关闭调度即停；无后台常驻。
- 同步间隔暂无设置界面（代码接口可用）。

### 变更文件清单
- 新增：`taskpilot/migrations.py`、`taskpilot/logutil.py`、`taskpilot/services/settings_service.py`、`CHANGELOG.md`
- 修改：`taskpilot/database.py`、`taskpilot/repository.py`、`taskpilot/config.py`、`taskpilot/app.py`、`taskpilot/services/scheduler.py`、`taskpilot/services/sync_service.py`、`taskpilot/ui/main_window.py`、`tests/test_core.py`、`README.md`、`TASKPILOT_PROJECT_STATE.md`
- 删除：无