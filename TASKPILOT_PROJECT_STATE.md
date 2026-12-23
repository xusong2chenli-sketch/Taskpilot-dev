# TaskPilot 项目状态
- 当前版本：**0.1.9-INT1 集成候选版**（TP-INT-001：R3 API 与 0.1.9 工作台集成修正；**待 ChatGPT 独立审核，未认定正式通过，不得提前合并 main/develop**；hnwb 真实带 Key 联调未做，旧 Key 已暴露禁用）
- 当前分支：`feature/TP-INT-001-r3-ui003-integration`（起点 `06c8801`；merge commit `796e21f468f1504a6b9d65575cee1e073e91a50b` 合入 R3 `e55b7934c3299045e48f7111e723c0e420381e63`；UI 基线 `cb04d97405c4f03c92734bda9a1f9ea79e0b7d73`；共同基准 `1a16933`）；main/develop=`6a2b38f26af179822875f8852060b91d252512b2` 未动；v0.1.4 标签完好
- 主题：TP-UI-003 工作台六区（0.1.9）＋TP-API-001-R3（递归脱敏/业务时区 Asia-Shanghai/状态映射权威/分页节流）集成；**本轮零数据库迁移（沿用 v6）**；发送安全机制与单节点规则零回退；真实企微发送仍禁用，不宣称 exactly-once

## TP-INT-001 集成轮（0.1.9-INT1，2026-12-23）
1. **合并**：`git merge --no-ff feature/TP-API-001-R3-hardening` → `796e21f`（双父 `06c8801`+`e55b793`，37 文件 +3612/−177）。冲突 2 处逐项解决：`config.py` 版本 `0.1.9-INT1`；`dashboard_page._refresh_impl` 保留 UI-003 `WorkbenchService.get_stats()` 服务链并吸收 R3 业务时区意图（R3 旧 `repo.dashboard_stats` 链路在 UI 重写后不存在）。`repository.py` 自动合并双方方法共存。未整目录覆盖。
2. **P1-1 业务时区**（`df57a85`）：`workbench_service` get_stats/get_system_states 改 `business_now()`；`topbar._tick_time`、`migrations._now_str`、`dashboard` 文案同口径；两夹具 `TODAY` 改 `business_now()`（非放宽断言，理由书面记录）。另修真实 UI 缺陷：`dashboard_page._on_task_selected()` 末尾补 `_refresh_control_bar()`（待核验任务误显可用按钮）。
3. **P1-2 状态映射文档**（`2eba947`）：`交付报告_TP-API-001-R3.md` §4「1创建中→pending」→「paused（状态待核验，非永久冻结）」，以 `REAL_STATUS_MAP[1]="paused"` 为准；全仓唯一矛盾处。
4. **P1-3 接口兼容**：8 项核对全部兼容无需改码（群主已脱敏列/sxjob 白名单三字段/无内部函数引用/TaskService 四方法边界一致/WorkbenchService 构造兼容/needs_review 无快捷重发/sender·license 恒 ok=False/错误出口已脱敏）。
5. **额外安全修复**（`ae1c129`）：`repository.add_send_log` 落库前 `sanitize_text()`（补全 R3 §2 出口，防 Key 经 send_logs 进事件流/导出）。
6. **集成专项**（`46ca3d2`）：`tests/test_tp_int001.py` 22 项（同载/双平台隔离与 Key 不外泄/三时区一致/状态映射与终态防复活/空库全零/筛选详情/needs_review/模拟标注）。
7. **测试**：全量 **695 项 OK（299.667s）**＝R3 622＋UI 621−R2 570＋22；专项 22 OK（6.999s）；compileall 通过；windows 真实渲染冒烟 SMOKE_OK 8 张截图（`docs/ui_screenshots_0.1.9-INT1/`）。原始日志 `docs/test_logs/*_0.1.9-INT1.log`。
8. **文档**：`docs/交付报告_TP-INT-001.md`、`集成测试报告_TP-INT-001.md`、`冲突处理说明_TP-INT-001.md`、`文件修改清单_TP-INT-001.md`、`已知问题与下一步建议_TP-INT-001.md`；README/CHANGELOG 升 0.1.9-INT1。
9. **未完成/阻塞**：hnwb 真实带 Key 联调（旧 Key 已暴露禁用）；sxjob 本次无真实请求（仅 R2 历史只读验证）；真实企微发送、授权服务器、离线 7 天、防回拨、EXE、多 wxid、端到端 exactly-once 均未实现。集成通过 ≠ 真实链路验收通过。
- Python：3.11+（本轮测试实际执行环境 Python 3.14.6）
- UI：PySide6_Essentials 6.12.1 + shiboken6 6.12.1（技术栈未变）
- 数据库：SQLite，结构版本 **6**（v3→v4→v5→v6 只增不改不删；v0 旧库逐级自动迁移，数据零丢失；v6 为 TP-016 外部任务快照/状态日志表+tasks 外部字段+两配置键）
- API 接口版本：**待外部平台正式 API 文档**（hnwb.net OpenAPI 实测不可获取，不猜测接口；0.1.8 起同步全链路经**本地模拟平台真实 HTTP 请求**验证——独立服务+X-API-Key 鉴权+分页+增量，非内部 Mock 数组；真实平台仍无请求，RealApiAdapter 仅占位、真实模式禁用）

## 本轮实现（0.1.5，对应任务书 P0×4 + P1×2）
1. **P0 统一发送授权（节点变更与发送竞态）**：新增 `services/send_authorization.py`。authorize 单事务：修改锁检查→节点快照（wxid+version）→精确匹配→唯一执行记录→发送租约；mark_sending→send→finalize 同事务联动执行记录终态+租约释放+日志；finalize 凭据失效 release_abandoned 兜底。节点修改三段式（抢锁→wait_leases_drained 默认10s→超时 abort_inflight_to_review→条件 UPDATE 写新配置 version+1+清扫+删锁，异常 finally 删锁）。修改期间 authorize 拒绝新发送；configure/confirm_pending 受锁与版本保护。**0.1.4 GuardedSender 残余竞态已消除**（7 项并发专项测试：在途安全完成/超时转核验/修改期间禁发/并发修改互斥/异常释锁回滚/旧节点任务不得在新节点执行/历史日志零改动）。
2. **P0 needs_review（防真实发送重复）**：超时恢复**一律** needs_review（不再自动 retry_wait/failed，retry_increment=False）；发送器异常→needs_review（aborted_exception）；节点修改等待超时→needs_review（aborted_node_change）。needs_review 非 failed 非终态，due/retry_ready/claim/run_due 均不领取，恢复扫描不重新入队。人工核验闭环见第 5 项。三类结果明确区分：可重试失败（原机制保留）/不确定（needs_review）/已确认成功（simulated）。
3. **P0 幂等保护基础**：send_executions UNIQUE(task_id,attempt)+部分唯一索引 idx_exec_inflight（在途互斥）；idempotency_key=external_task_id#attempt；send_logs 增 execution_id/external_task_id（迁移仅回填空值）；执行记录含节点快照/状态/起止时间；授权、状态、日志同事务（触发器注入全回滚测试）。`sender.py` 新增 IdempotentSenderAdapter ABC（send_with_key）——**真实适配器幂等接口仅设计；端到端 exactly-once 未实现，如实声明**。
4. **P0 节点修改安全**：单机单节点规则与五层校验链全保留；修改期间禁新发送；在途安全完成或转核验；旧节点任务不得在新节点执行；不删除历史任务与发送日志（change_node 前后 send_logs 逐行相等测试）；不匹配 pending/retry_wait 清扫 failed 记原因；sending 与终态不动。
5. **P1 人工核验服务与界面**：`services/review_service.py`（list_pending 联最近执行上下文；confirm_sent→simulated、confirm_not_sent→pending 保留 retry_count；reason 必填 strip 空拒绝；条件 UPDATE WHERE status='needs_review' 防并发，双操作并发仅一成功；同事务 send_logs+review_logs+执行记录终态+残留租约 closed_by_review）。GUI：主窗口"待核验任务"→ReviewDialog 8 列（任务ID/外部任务ID/节点wxid/群名称/计划发送时间/最近执行时间/最后错误或不确定原因/核验状态）+确认已发送/确认未发送并重新入队/查看执行日志/刷新/关闭；二次确认默认 No+原因必填（空原因警告拦截）；ExecutionLogDialog 9 列执行记录+5 列核验记录；STATUS_LABELS 增"待人工核验"。
6. **P1 回归测试**：旧 145 项全保留（4 处断言按书面豁免改写：test_reliability RecoveryTests 三用例+test_stability:188，均为 needs_review 新语义；test_node_rule 链式迁移断言改 SCHEMA_VERSION 属数据适配）；新增 tests/test_send_safety.py 37 项（迁移零丢失3/授权幂等7/节点并发7/异常释租2/崩溃恢复3/核验闭环6/多线程多进程2/offscreen GUI7）。**全量 182 项 OK（36.265s）**，完整原始日志 docs/测试日志_0.1.5.md。

## 复审修复轮（第五次审核三个 P0，2026-12-22）
1. **P0-1 执行序号独立递增**：authorize 事务内 `MAX(attempt)+1` 分配，与 retry_count 解耦；核验重入队不再撞 UNIQUE(task_id,attempt)；首次执行恒为 1。提交 1a927e6ae8e54e8713822a1f5c046d4f451918fb。
2. **P0-2 心跳+存活确认+fencing（v4→v5）**：send_leases 增 heartbeat_at/fence_token；发送期间 daemon 心跳线程续租（默认 5s）；recover_stale/节点修改接管前 lease_alive 检查，**存活不接管**；接管 rotate_fence 轮换令牌——旧执行者心跳续租/finalize 主 UPDATE（EXISTS 令牌条件）/release_abandoned 三处全部失效；节点修改延长等待后 force 强制接管转 needs_review。提交 6f67b28a6930646807e76f22653efd14a63b8efe。
3. **P0-3 修改期间安全回队**：authorize 因修改锁拒绝时 release_claim_to_pending 条件恢复 pending（不计失败、同事务写日志），修改完成后正常调度；其他拒绝仍 failed。提交 06cb70894dfedef1a41728095274a18c6a1886aa。
4. 新增 10 项测试（首次序号/多轮核验/HeartbeatFencing×7/真实改节点回队全流程）；全量 **192 项 OK（37.376s）**。

## TP-015-FIX01 轮（0.1.5.1，2026-12-22）
1. **人工核验存活守卫**：confirm_sent/confirm_not_sent 事务内 lease_alive 检查，执行者存活则拒绝核验（状态/租约/执行记录/核验日志全不变）；_close_execution 只释放失联租约；send_logs.attempt 对齐执行记录序号。提交 61100aeed8e2f8b4f7a3bc705741483de0203ef9。
2. **废除强制接管+节点修改安全取消**：abort_inflight_to_review 删除 force 路径；change_node 延长等待后仍有存活执行者→安全取消本次修改（配置不变、锁释放、中文提示）。提交 7d2111fa023182f36a54d9cab74f8681b916dbd8。
3. **补强测试**：新增 Fix01ConservativeProtectionTests 7 项+多轮核验断言强化+旧 force 用例按新语义改写。提交 993cf7be4564fef555e34c344d717345f0ee254d。全量 **199 项 OK（38.490s）**。
4. **无数据库结构变更**（沿用 v5）；备份方案见迁移说明。限制如实记录：模拟发送无法物理确认执行者停止→保守阻断，不声称 exactly-once。

## TP-016 轮（0.1.6，2026-12-22）
1. **P0 API 配置模块**：services/api_config_service.py 新建。app_settings 键 api_config（base_url/api_key/auto_sync_enabled/connection_state/last_sync_at/last_sync_result/last_sync_error）；URL 校验（http/https+netloc）；Key 密码形式+掩码（不进日志/异常/GUI 明文/Git）；重启保留、可修改可清空；Key 为空禁止真实同步；测试连接永远明确提示"尚未配置真实接口"（不伪造成功）。**加密存储未实现（明文保存），Windows 凭据方案仅预留。**提交 6010b532c56d00a9fe7710154182bb160b0f5fc7。
2. **P0 同步架构**：ExternalTask 十字段标准对象（external_task_id/title/wxid/group_name/message/scheduled_at/status/source/created_at/updated_at）；七项统计（获取/新增/重复跳过/wxid不匹配/wxid为空/格式错误/失败）；单条失败不丢批、整批异常不清空任务、去重、节点修改期间整批安全拒绝；外部快照脱敏入库（task_external_meta，剔除凭据字段+redact_note）；非 detailed 模式严格兼容旧四键。提交 00b4dea1326d107045dea64c6fdfe7ae19c13cbe。
3. **P0 API 任务群配置**：services/task_group_service.py 新建。键 api_task_group_config；默认群名配置/修改/启停；原始群名保留；resolve_group 三态（mapped/unmapped/disabled），无映射规则不与企微群名自动等同；mappings 预留。提交 e49eed3e3a3e7e038ae8931bd587ff0ce3851466。
4. **P0 自动同步**：默认 30 秒（5～3600）、手动立即同步、暂停/恢复、sync_now 非阻塞互斥+SyncWorker._busy 防重复、QThread 不阻塞界面、关闭安全停止、失败记 last_sync_error 不崩溃不清空任务。全部 MockTaskAdapter 模拟验证。
5. **P1 外部状态映射框架**：services/external_status_service.py 新建。pending/paused/stopped/completed/cancelled 五态；paused/stopped/cancelled 仅非 sending 落库（新本地状态不被调度领取）；completed 终态不覆盖；**sending 中收到停止/暂停一律转 needs_review 遵守既有发送保护**；未知状态不执行（置 paused+记异常）；状态变化写 sync_status_logs（来源/时间/前后状态）；状态同步异常保留原状态。
6. **P0 单节点 wxid 规则零回退**：空/NULL/纯空格/不匹配拒绝导入；仅精确匹配进可执行队列；发送前再校验；五层校验链与发送安全机制（授权/租约/心跳/fencing/核验存活守卫/节点修改安全取消）原样保留。
7. **P1 展示**：显示名"API编号_任务标题"；主表追加显示名称/外部任务ID/同步时间/外部状态 4 列（前 8 列不变）；按外部 ID 查询（search_tasks external_keyword）。提交 a1dd425289259caa7b1398ae8afc81662585ff5c。
8. **数据库 v6**：tasks 增 6 列+task_external_meta+sync_status_logs+idx_sync_status_task+补播两配置键（空库与升级库一致）；幂等、失败回滚、历史零丢失（MigrationV6Tests 5 项）。
9. **测试**：新增 tests/test_api_sync.py 74 项（配置13/引擎11/节点8/自动5/任务群8/状态14/迁移5/展示3/GUI7）；旧 199 项全保留（1 处迁移版本断言适配并增强，书面豁免）。全量 **273 项 OK（54.958s）**。提交 da48871be9b6e4db0f34344e13677de27ab51fe3。

## TP-UI-001 轮（0.1.6 增量，2026-12-22）
1. **统一主窗口壳**：Sidebar（固定导航：工作台/任务中心/数据中心/系统管理）+ TopBar（版本/运行/节点/同步/企微"未接入"/托盘入口）+ QStackedWidget 十页；默认 1280×800；既有服务/信号/双 QThread runner/关闭超时保护/旧对话框全部保留。提交 3669f373409bc46499d2ac98e62781d7c2d9154b。
2. **统一主题与组件**：styles/theme.py 唯一视觉来源；components（status_badge 唯一 STATUS_LABELS/status_card/feedback/sidebar/topbar）；十页统一空态/错误/反馈。
3. **工作台首页真实数据**：五卡片=repo.dashboard_stats（SQLite 实时统计，禁止虚假固定数据）；运行状态区；最近任务双击详情。repository 追加 dashboard_stats/recent_tasks/search_send_logs 三只读方法。
4. **业务页面**：任务管理（时间区间筛选+详情）、发送计划（只读）、群配置（外部/本机群名分开保存+updated_at）、同步页（Key 掩码/可见性切换/模拟标注/同步日志）、发送记录（筛选）、人工核验（存活守卫拒绝原样）、节点设置、授权（占位禁用+开发测试标注）、系统设置（ui_settings 持久化/日志查看/数据库状态；开机启动/检查更新禁用+说明）。
5. **托盘与窗口行为**：QSystemTrayIcon（双击恢复/右键显示与退出）；close_action 默认 exit（ask/tray 可选），关闭仍走原安全收尾；托盘不可用回退最小化。
6. **零数据库迁移**（沿用 v6）；app_settings 运行时键 ui_settings（默认值回退）。单节点规则与发送安全零回退；页面切换不重复建连接/起线程（专项断言）。
7. **测试**：tests/test_ui_framework.py 30 项（提交 b20e22537acf0aa04688253a4aa321e87194c067）；全量 **303 项 OK（69.286s）**，旧 273 项零适配零豁免；windows 冒烟 SMOKE_OK + 11 张截图（docs/ui_screenshots_0.1.6/）。
8. **界面基准**：docs/UI设计规范_TP-UI-001.md 为后续所有版本长期基准；未实现功能一律"未接入/模拟/开发测试状态"标注，不得包装成已实现。

## TP-UI-002 轮（0.1.7，2026-12-22）
1. **服务层集成基础**：APP_VERSION 0.1.7；record_sync_result 九键持久化（兼容旧四键）；TaskGroupService 映射 add/update/remove+operation_log（上限 200，中文操作文案，ValueError 业务校验）；search_send_logs 外部编号双来源匹配。提交 5482b6883e2004b3108543f04b2876c635c96913。
2. **业务页面接入**：工作台六卡片（新增任务总数）真实统计；任务搜索双字段+详情创建时间；同步页七项统计+手动同步防重复（done/error/busy-skipped 全路径恢复，修复 busy 分支缺口）+模拟/明文警示；群配置 CRUD+删除二次确认+操作记录表；发送记录模拟标注+任务详情入口；核验防重复（finally 恢复）零绕过存活守卫；节点变更记录表；feedback.report_error 统一异常八页面接入。提交 6cad774e1c319f9e31108c2fb5f8c0cdb8b25a39。
3. **零迁移**：SCHEMA_VERSION 保持 6；操作记录存 api_task_group_config JSON（旧配置缺键兜底空数组）、九键统计存 api_config JSON；v5→v6 升级界面可见历史专项验证。
4. **测试**：tests/test_ui_integration_tp002.py 34 项（提交 1e6570119c65034751ff23d8ce6004e85514937c）；全量 **337 项 OK（87.260s）**；旧 303 项仅 1 处标题版本断言书面豁免；windows 冒烟 SMOKE_OK+11 张截图 docs/ui_screenshots_0.1.7/。首跑两问题如实记录（模态桩缺失挂起=测试缺陷；外部编号搜索失败=实现缺陷已修）。
5. **待处理问题延续**：发送安全（模拟发送无法物理确认执行者停止，exactly-once 未实现）与 API Key 明文存储**继续保留清单，未标记已解决**。
6. **设计边界**：本地毫秒级短查询 GUI 线程同步执行；耗时同步/调度 QThread 后台+队列信号回 GUI+关闭限时收尾（沿用 TP-UI-001 基线，未做破坏性异步重构）。

## TP-API-001 轮（0.1.8，2026-12-22）
1. **独立模拟平台 HTTP 服务**（mock_platform/，仅标准库 ThreadingHTTPServer，独立 SQLite，可 `python -m mock_platform --port 8765` 单独启动）：X-API-Key 鉴权（hmac，/health 免鉴权）、GET/POST/PUT/DELETE、JSON 统一错误响应、分页、增量（updated_since 严格大于）、任务 CRUD+暂停/恢复/停止/取消+软删除（模拟专用）、11 种故障注入（次数限定自动复位）、fixtures 重置；26 条虚构任务覆盖十三类场景；canonical_iso 统一 +0800 时间格式。提交 c201196f26441d3899e964ebc31645cb38d1250d。
2. **真实 HTTP 适配器**：HttpMockApiAdapter（urllib 真实请求、分页聚合、增量游标、错误映射 AUTH/SERVER/NETWORK/FORMAT、ISO 时区→本地 naive、十字段统一转换、单条坏记录不丢批）；RealApiAdapter 占位（NotImplementedError，未猜测真实接口）。**TaskPilot 不读取模拟服务内部数据库、不直接调用 Mock 数组**（核心验收原则）。提交 e64af3807ba2f0345f95996c2736f7b0d8baab38。
3. **同步引擎增强**：增量游标存 api_config.incremental_cursor（拉取成功即推进，单条坏数据不阻塞；整批失败或节点未配置/修改中保留旧游标防漏拉；清空配置清游标）；_apply_content_change 变更检测（updated_at 推进+内容差异→repository.apply_external_content_update 白名单四字段单事务更新，sending/needs_review/终态只记日志）；wxid 变更不更新归属、不匹配置 paused；统计新增 updated 键；旧 MockTaskAdapter 路径行为零变化。
4. **API 配置页与装配**：APP_VERSION 0.1.8；API 模式下拉（模拟可选/真实禁用）；常驻横幅"当前连接的是 TaskPilot 本地模拟平台，不是真实业务平台"；test_mock_connection 真实 HTTP /health（文案不含"连接成功"，旧 test_connection 一字未动）；统计行加"变更 X"；MainWindow 按配置自动装配 HTTP 适配器（签名变化重建）。提交 fd0e86675e1d07d3003f9763263c96d18807b89a。
5. **零数据库迁移**：SCHEMA_VERSION 保持 6；api_mode/incremental_cursor 存既有 api_config JSON（API_CONFIG_DEFAULT 补播幂等）。
6. **测试**：tests/test_mock_platform_api.py 57 项（9 类全部真实 HTTP）；旧 337 项零删除/跳过/放宽（仅 test_ui_framework:355 标题版本断言书面豁免）；全量 **394 项 OK（148.538s）**；windows 冒烟 SMOKE_OK pages=13（真实 HTTP 同步 21 条/外部暂停同步/故障 500 提示/缩放/安全关闭），截图 docs/ui_screenshots_0.1.8/。提交 04e5b035437db43bc61d2a3564a1a0354a9fe015。过程问题如实记录（RLock 死锁/close_connection 挂起/canonical_iso 混合格式，均修实现不放宽测试）。
7. **hnwb OpenAPI 查证**：https://hnwb.net 为"怀宁微帮"招聘门户，openapi.json 被 SPA 兜底返回首页 HTML→**文档不可获取**；未猜测接口；正式请求提供 openapi.json；12 项缺失文档清单见 docs/已知问题与下一步建议_TP-API-001.md。
8. **待处理问题延续**：发送安全与 API Key 明文存储**继续保留清单，未标记已解决**；exactly-once 未实现；增量-only 删除盲区（外部软删除不自动取消本地任务，保守保留）。
9. **文档收口**：docs/ 十二份新文档+三日志 md+13 张截图；README/CHANGELOG 升 0.1.8。提交 07dca09bd5d3fb25f5ffce8553303bcfa61e210e。

## TP-API-001-R1 轮（0.1.8-R1，2026-12-22）
1. **DPAPI 密钥安全存储**（security_store.py，ctypes crypt32 当前用户范围）：加密落盘/解密回填；失败回退明文＋key_encrypted=False 明示；解密失败空 Key＋key_decrypt_failed 标记不返密文。set_api_mode 放开 real（须地址+Key，清游标）；test_real_connection 只读探测为 connected_verified 唯一升级入口；legacy test_connection 语义保留。提交号见 Git 节（待回填）。
2. **真实只读适配器**（real_api_adapter.py 占位重写）：HnwbReadonlyClient 仅 GET＋X-Api-Key 头（不进 URL/日志/异常）；五接口 task_list/task_detail/group_list/group_label_list/job_info＋health_check；错误矩阵 401/403→AUTH、429→SERVER 限流、90002→AUTH、未知业务码保守 SERVER、超时→NETWORK、坏 JSON→FORMAT；RealApiAdapter 分页聚合/映射/raw 保留/空 Key 零请求；supports_incremental=False 不宣称真实增量。**sync_service._redacted_raw 修复嵌套 raw 凭据脱敏缺口（首跑测试暴露的真实缺陷，修实现不放宽测试）。**
3. **职位服务层**：job_models.py（JobInfo 标准对象＋JobMessageBuilder 模板可配置/未知占位符拒绝/多职位不静默丢失/缺字段"（未提供）"）；job_info_service.py（职位 ID 只认明确命名键，messages JSON 字符串递归解析，非法明确报错；端到端任一失败整体拒绝）；job_detail_url.py（URL 集中管理，/job/{id} 网页格式首页实测可开，/pages/jobs/detail 小程序路径 verified=False，ID 白名单防注入）。
4. **外部群映射**（group_mapping_service.py）：chat_id→本机企微群名人工映射零自动关联；群列表/标签只读缓存 app_settings 单键；留痕上限 200。
5. **UI 增量（沿用 TP-UI-001 未重新设计）**：APP_VERSION 0.1.8-R1；PlatformQueryWorker 后台只读查询防重叠；同步页 real 启用＋模式文案＋DPAPI 提示＋职位模板对话框；群配置页外部群映射区（7 列表）；任务详情职位消息预览（只读不发送）；工作台四态；"[真实只读同步]"标注。
6. **零数据库迁移**：SCHEMA_VERSION 保持 6；加密 Key/群缓存/职位模板均存既有 app_settings JSON 键。
7. **测试**：tests/test_real_api_tp001r1.py 84 项（11 类本地桩仅 GET/故障注入 9 种/虚构脱敏数据）；A 类模拟专项 57 项无退化；全量 **478 项 OK（132.471s）**；3 处旧断言书面豁免（real 模式启用/空 Key 防护/选项启用，任务书 §二/§六 授权）；首跑 82 过 2 败如实记录（键名笔误＋嵌套 raw 脱敏缺陷）；NO_PROXY 环回直连处置系统代理假失败（未改系统设置/产品源码）；windows 冒烟 SMOKE_OK 16 张截图 docs/ui_screenshots_0.1.8-R1/。
8. **真实验证阻塞（如实标注）**：真实平台带 Key 调用未执行——OpenAPI JSON＋只读 Key 待用户提供；messages 真实脱敏样例、/job/info 真实字段、分页真实语义、/pages/jobs/detail 小程序访问方式均未验证（验收 §九.4/5/7 未闭环）。公开无 Key 探测真实证据：/openapi/ 返回 90002；/pages/jobs/detail 重定向回首页；/job/2286 浏览器可开。
9. **待处理问题延续**：真实企微发送仍禁用；exactly-once 未实现（TP-015 保留）；DPAPI 不可用时明文回退风险明示；增量-only 删除盲区保留。
10. **文档收口**：docs/ 十份 R1 文档＋交付报告＋双原始日志＋16 张截图；README/CHANGELOG/STATE 升 0.1.8-R1。

## 已真实实现（0.1.2/0.1.3/0.1.4 建立，本轮全部保留）
- 原子认领（条件 UPDATE+SQLite 写锁）+claimed_at 凭据；终态与日志同事务；finalize 凭据校验
- 失败重试：retry_wait、线性退避 n×60s、max_retries 不含首次（总执行=1+n）、不可重试直接终态
- 并发导入原子去重（ON CONFLICT DO NOTHING）+节点过滤；sending 编辑/删除双保护
- 多进程防重（subprocess 实测，本轮再次通过）；独立连接+timeout=5s+busy_timeout=5000
- 后台 QThread+worker：停止标志+超时保护+重试收尾（上限3次），绝不 terminate
- 单节点五层校验链（同步/服务层/调度门控/认领后再验/发送守卫）；节点变更日志无凭据
- 迁移框架：v0 先置 1 逐级迁移、逐条 execute 事务原子、幂等可重跑、高版本拒绝
- 界面：任务 CRUD、筛选搜索、发送日志、同步与重试设置、节点配置、蓝白中文

## 模拟实现（明确标注）
- 企业微信发送：MockWeComSender（GuardedSender 守卫+发送授权租约）——不操作真实企业微信
- 任务同步：0.1.8 起为**本地模拟平台（mock_platform/）真实 HTTP 通信**——独立服务进程、真实网络端口、X-API-Key 鉴权、分页/增量/故障注入，全部标注"模拟专用"，**不是真实业务平台**；未配置模拟平台时回退旧 MockTaskAdapter（内置示例，不连接任何外部平台）；0.1.8-R1 起真实只读适配器已实现（五接口/错误矩阵/脱敏，本地桩 84 项验证；**真实平台带 Key 调用待 OpenAPI JSON＋只读 Key，未完成真实验证**）

## 占位功能
- 一机一码授权、离线 7 天、防时间回拨（LicenseService 接口骨架，本轮未改授权规则）

## 尚未实现（任务书本轮明确暂缓）
- 真实企业微信发送、授权服务器、离线 7 天校验、防时间回拨、EXE、多 wxid；**真实外部 API 只读适配已实现（0.1.8-R1），真实平台带 Key 验证待 OpenAPI JSON＋只读 Key**（messages 真实样例/职位真实字段/分页真实语义/小程序页面访问方式未验证）
- ~~API Key 加密存储~~ **已实现（0.1.8-R1，Windows DPAPI 当前用户范围）**；DPAPI 不可用时回退明文＋key_encrypted=False 明示风险
- ~~群名称映射管理界面~~ **外部群 chat_id 人工映射已实现（0.1.8-R1，零自动关联＋群/标签只读缓存）**；旧群名 mappings 配置级结构保留
- 端到端 exactly-once（仅本地幂等基础+接口设计）
- 执行中任务主动中断/超时取消（现为认领超时检测+转核验）

## 尚未验证
- GUI 人工桌面交互（offscreen 57 项 GUI 测试+windows 原生冒烟通过；托盘图标真实点击/ask 弹窗鼠标操作/多显示器与高 DPI 组合未人工验收）
- 真实企微发送（仍禁用，无从验证）；真实 API 只读调用（适配已实现，带 Key 真实验证阻塞于用户提供 OpenAPI JSON＋只读 Key）
- 长时间运行稳定性（数小时级以上）

## 已知 Bug / 限制（摘要，详见 docs/已知问题与下一步建议_0.1.5.md）
- **（已解决）GuardedSender 残余竞态**：0.1.5 统一发送授权+租约+修改锁消除；节点修改不能绕过在途发送保护
- **（已消除自动重发路径）at-least-once**：超时/异常一律 needs_review 人工核验，不再自动重发；但端到端 exactly-once 仍未实现，真实发送"已发出未记录"窗口靠核验兜底
- 节点修改在途等待默认 10 秒：真实发送耗时更长时需调大 lease_wait_seconds，否则在途转核验增加人工量
- 节点变更清扫为终态：改回原节点不自动恢复，需手动新建
- needs_review 无自动提醒：依赖用户主动打开核验界面（安全但可能延迟处理）
- 认领超时阈值须大于真实发送最大耗时；恢复扫描无法区分崩溃与缓慢执行（误接管后果现为转核验，风险降低）
- created_at/updated_at（UTC）与 scheduled_at（本地时间）两套时间语义并存（0.1.0 遗留）
- 关闭超时重试达上限后窗口保持并警告（保护性设计）；调度由 GUI 定时器触发，关闭即停；多实例防重限同一数据库文件

## 测试状态（真实执行）
- 全量（TP-API-001-R1 轮，最新）：**478 项全部通过（0 失败/0 错误/0 跳过，132.471s，EXIT=0）**——core27 + reliability37 + stability17 + gui20 + node_rule44 + send_safety54 + api_sync74 + ui_framework30 + ui_integration34 + mock_platform57 + real_api_tp001r1 84；R1 专项 84 项 OK（41.517s，本地桩仅 GET）；A 类模拟专项 57 项无退化；compileall 通过；windows 冒烟 SMOKE_OK 16 张截图 docs/ui_screenshots_0.1.8-R1/；原始日志 docs/test_logs/full_regression_0.1.8-R1.log＋new_tests_0.1.8-R1.log（随 ZIP 交付不入 Git）；报告 docs/测试报告_TP-API-001-R1.md；3 处旧断言书面豁免（test_mock_platform_api：real 模式启用/空 Key 防护/选项启用，任务书 §二/§六 授权）；首跑 82 过 2 败如实记录并修复（测试键名笔误＋源码嵌套 raw 脱敏真实缺陷）；系统代理截获环回致假失败→测试命令 NO_PROXY 环回直连（未改系统设置/产品源码）
- 全量（TP-API-001 轮）：**394 项全部通过（0 失败/0 错误/0 跳过，148.538s）**——core27 + reliability37 + stability17 + gui20 + node_rule44 + send_safety54 + api_sync74 + ui_framework30 + ui_integration34 + mock_platform_api57；专项 57 项 OK（61.201s，全部真实 HTTP）；compileall 含 mock_platform 通过；windows 冒烟 SMOKE_OK pages=13+13 张截图；日志 docs/测试日志_TP-API-001.md（394 全文）、新增测试日志_TP-API-001.md（57 全文）、冒烟日志_TP-API-001.md、报告 docs/测试报告_TP-API-001.md（§12 十八项对照+五类标注）；旧测试唯一书面豁免 test_ui_framework:355 标题版本断言
- 全量（TP-UI-001 轮）：**303 项全部通过（0 失败/0 错误/0 跳过，69.286s）**——core27 + reliability37 + stability17 + gui20 + node_rule44 + send_safety54 + api_sync74 + ui_framework30；日志 docs/测试日志_TP-UI-001.md、报告 docs/测试报告_TP-UI-001.md（五类标注+§9 验收对照）；windows 冒烟+11 张截图
- 全量（TP-016 轮）：**273 项全部通过（54.958s）**；日志 docs/测试日志_0.1.6.md、报告 docs/测试报告_0.1.6.md（五类标注）
- 专项（TP-016）：74 项 OK（11.729s）；compileall 通过；windows 原生冒烟通过（标题 0.1.6、主表 12 列、两对话框、安全关闭）
- 历史轮次：FIX01 199 项（38.490s）、复审 192 项、首轮 182 项日志均完整保留（docs/测试日志_0.1.5*.md）
- 旧测试全保留、不删除不跳过；本轮唯一适配：test_send_safety 迁移版本断言改引用 SCHEMA_VERSION 并增强 v6 列断言（书面豁免见测试报告第三节）；历史轮豁免记录原样保留
- 测试过程问题如实记录：GUI tearDown 信号竞态崩溃已修复、两处新测试预期错误与一处恒真断言已修正（测试报告第四节）
- 详见 `docs/测试报告_0.1.6.md` 与 `docs/测试日志_0.1.6.md`

## Git（分支与完整 Commit ID）
- **当前分支：feature/TP-API-001-mock-platform-api**（基于 feature/TP-UI-002-service-integration HEAD=b250bcf28ac5cc3345300d0b0a16fd178fece5be；main/develop=6a2b38f26af179822875f8852060b91d252512b2 未经审核不动；v0.1.4 标签完好；不强制推送、不合并 PR、不打 Tag）
- TP-API-001-R1 轮新增提交（按模块，基线 ba0a312760fb302f0a3dd490d376f15fceb27030）：
  - ea97cf71952f5fa1e6a4240a41d03c887d898a30 feat(security): DPAPI密钥加密存储+real模式门控+只读连接测试
  - 849449d6433ae8ba1904b22f8802ade0cc45275e feat(api): 真实hnwb只读适配器五接口+错误矩阵+嵌套raw凭据脱敏修复
  - 094a3900038e2e4c2a87a836a32259420fa65650 feat(job): 职位标准对象/ID解析/详情链接/消息模板+外部群chat_id人工映射
  - a5dc59a062c85644c50863ec92ad7462517425e2 feat(ui): 真实只读模式UI增量+职位消息预览+外部群映射区+版本0.1.8-R1
  - 3c6dcbab02580016b418a4b3565d6e7cc3b8ae89 test(api): R1专项84项(本地桩只读)+3处旧断言书面豁免
  - 6b08c29bf9c08009fc379ed68a31ccaf68a24c30 docs(api): TP-API-001-R1交付文档+README/CHANGELOG/STATE升0.1.8-R1
  - 07b6675ff6ce2a5e1886e386ee0691faeba5ecaa docs(api): 回填TP-API-001-R1六模块提交完整Commit ID
  - 其后为打包复验补记提交，最终 HEAD 以远程分支 feature/TP-API-001-mock-platform-api 最新提交为准
- 交付包：TaskPilot_开发测试版_0.1.8-R1.zip（195 文件，5,955,969 字节，SHA256=75b1bf56d8ab20e136661e2bcba27494c099461a2b2a3e265e1aaeac93e2854e）；解压独立复验：compileall 通过＋84 项 OK（41.437s）＋windows 启动冒烟 SMOKE_OK（标题 0.1.8-R1）。推送 ba0a312..07b6675（系统代理 33210＋openssl 后端；6528 端口已关闭、schannel 挂起如实记录）。
- TP-API-001 轮新增提交（按模块）：
  - c201196f26441d3899e964ebc31645cb38d1250d feat(mock-platform): 独立模拟平台HTTP服务（鉴权/分页/增量/CRUD/故障注入/fixtures）
  - e64af3807ba2f0345f95996c2736f7b0d8baab38 feat(sync): HTTP适配器+增量游标+变更检测+内容更新白名单+模拟连接测试
  - fd0e86675e1d07d3003f9763263c96d18807b89a feat(ui): API模式切换+模拟横幅+HTTP适配器装配+版本0.1.8
  - 04e5b035437db43bc61d2a3564a1a0354a9fe015 test(api): 真实HTTP专项57项+标题断言书面豁免
  - 07dca09bd5d3fb25f5ffce8553303bcfa61e210e docs(api): TP-API-001 交付文档+截图+README/CHANGELOG/STATE 升0.1.8
  - 其后为提交信息回填与解压复验补记提交，最终 HEAD 以远程分支 feature/TP-API-001-mock-platform-api 最新提交为准
- 历史分支：feature/TP-016-api-sync-foundation（基于 feature/TP-015-send-safety HEAD=9b0095487477fdea1b084e17da86203a38b9751e）；feature/TP-UI-002-service-integration（收口 b250bcf）
- TP-016 轮新增提交：
  - 6010b532c56d00a9fe7710154182bb160b0f5fc7 feat(sync): v6迁移+外部任务标准对象+API配置服务
  - e49eed3e3a3e7e038ae8931bd587ff0ce3851466 feat(task-group): API任务群配置服务
  - 00b4dea1326d107045dea64c6fdfe7ae19c13cbe feat(sync): 同步引擎七项统计与外部状态映射框架
  - a1dd425289259caa7b1398ae8afc81662585ff5c feat(ui): 外部平台配置/任务群/自动同步与展示
  - da48871be9b6e4db0f34344e13677de27ab51fe3 test(sync): 专项测试74项+迁移版本断言适配
  - 其后为 build(docs) 版本收口提交，完整 ID 以远程分支最新 HEAD 为准（docs/PR材料_TP-016.md）
- TP-UI-001 轮新增提交（基线 58219f7c5ed89ce605ed9b80816d941b1357357e）：
  - 3669f373409bc46499d2ac98e62781d7c2d9154b feat(ui): 统一主窗口框架/导航/顶栏/十页/主题组件/托盘
  - b20e22537acf0aa04688253a4aa321e87194c067 test(ui): 界面框架专项测试30项
  - 其后为 docs(ui) 文档收口提交，完整 ID 以远程分支最新 HEAD 为准
- 历史分支：feature/TP-015-send-safety（基于 origin/develop=6a2b38f；main 未经审核不动）
- a8680908686bf1efdcc5984ef1c76156987ec254 feat(db): v4迁移
- 7ef729969122defaba64f692f6d8f95f7189c526 feat(send): 发送授权与节点协调
- 63c0bf7a23f31e065d2ea93109934d8f78b24a65 feat(review): 人工核验服务
- 9049c4a3f44d0755b05314f7038343a92630fbf3 feat(ui): 核验界面
- 430c6750d5a48852234d775284d91aaff954a761 test(reliability): 专项测试37项
- 328078de7ad989fb7e0ca606d0099ea9b601f323 build(docs): 版本收口 0.1.5 与交付文档
- 07147cd33eaac8de1b870cd2bdfd73c58f9edbaa docs(pr): TP-015 合并请求材料（docs/PR材料_TP-015.md）
- 37430ea33a647e9b5ea20e93dfb8f7452656cea8 docs(pr): 补全收口与材料提交号引用
- dfcc865cd4a7bc24c146890f23c43a3a45844341 docs(test): 补记 ZIP 解压复验结果
- 1a927e6ae8e54e8713822a1f5c046d4f451918fb fix(send): 执行序号独立递增（复审P0-1）
- 6f67b28a6930646807e76f22653efd14a63b8efe fix(send): 心跳+存活确认+fencing，v5迁移（复审P0-2）
- 06cb70894dfedef1a41728095274a18c6a1886aa fix(scheduler): 修改期间安全回队pending（复审P0-3）
- ea68328750107e325a4ac02ba4129fde3a7c2657 / 84d8d1fb9e4effee061bf6dd5ab67e1b676fa4d1 / 36e5fea62074f00915752f37b11bbd2cb35de899 复审轮文档收口
- 61100aeed8e2f8b4f7a3bc705741483de0203ef9 fix(review): 核验存活守卫（FIX01 P0-2）
- 7d2111fa023182f36a54d9cab74f8681b916dbd8 fix(send): 废除强制接管+节点修改安全取消（FIX01 P0-2）
- 993cf7be4564fef555e34c344d717345f0ee254d test(reliability): FIX01 新增7项+断言强化
- 其后为 FIX01 文档收口提交，以远程分支最新 HEAD 为准

## 下一步
1. **TP-016 轮提审（PR 仍为审核草稿，审核通过才合并 develop，发布时再合 main+Tag，不得提前合并）**；0.1.5.1（TP-015）分支同样待审，合并顺序由审核方裁定。
2. **真实平台验证（阻塞项，0.1.8-R1 遗留）**：用户提供 hnwb.net OpenAPI JSON＋只读 API Key 后，执行带 Key 真实只读调用——messages 真实脱敏样例取证、/job/info 真实字段核对、分页真实语义验证、/pages/jobs/detail 小程序访问方式验证（验收 §九.4/5/7 闭环）；只读适配器代码已就绪。
3. ~~API Key 安全存储~~ **已完成（0.1.8-R1，DPAPI）**；遗留：DPAPI 不可用环境的明文回退风险明示，旧明文 Key 迁移清理待真实 Key 到位后执行。
4. ~~群名称映射管理界面~~ **外部群 chat_id 人工映射已完成（0.1.8-R1）**；遗留：同步失败退避策略、真实增量语义验证。
5. Windows 真实桌面人工验收（外部平台配置/任务群/核验界面交互、长时间运行）。
6. 真实发送方案设计：优先平台 API 幂等键；needs_review 常态兜底；实现 send_with_key 与执行取消。
7. 授权服务器与客户端校验（一机一码/离线7天/防回拨）独立阶段开发。