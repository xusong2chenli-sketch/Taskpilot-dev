# TaskPilot 项目状态
- 当前版本：0.1.5.1 开发测试版（TP-015-FIX01 保守执行保护补强完成，**待审核，未认定正式通过，不得提前合并**）
- 基线：0.1.4（基准 Commit 416a998b98e615aae3d445cf7daaac724c08a5e4；分支 feature/TP-015-send-safety 基于 origin/develop=6a2b38f）
- 主题：发送安全与可靠性加固（增量开发，未推倒重写，未删既有功能，未改授权规则）
- Python：3.11+（本轮测试实际执行环境 Python 3.14.6）
- UI：PySide6_Essentials 6.12.1 + shiboken6 6.12.1（技术栈未变）
- 数据库：SQLite，结构版本 **5**（v3→v4→v5 只增不改不删；v0 旧库逐级自动迁移，数据零丢失；v5 为复审 P0-2 心跳/fencing 增列）
- API 接口版本：待外部平台资料确认（当前仅适配器接口 + 模拟数据源）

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
- 任务同步：MockTaskAdapter——不连接任何外部平台

## 占位功能
- 一机一码授权、离线 7 天、防时间回拨（LicenseService 接口骨架，本轮未改授权规则）

## 尚未实现（任务书本轮明确暂缓）
- 真实企业微信发送、真实外部 API 同步、授权服务器、离线 7 天校验、防时间回拨、EXE
- 端到端 exactly-once（仅本地幂等基础+接口设计）
- 执行中任务主动中断/超时取消（现为认领超时检测+转核验）

## 尚未验证
- GUI 人工桌面交互（offscreen 27 项+windows 原生冒烟通过；鼠标/真实模态框/渲染/DPI 未人工验收）
- 真实企微发送与真实 API（能力不存在，无从验证）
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
- 全量（FIX01 轮）：**199 项全部通过（0 失败/0 错误/0 跳过，38.490s）**——core27 + reliability37 + stability17 + gui20 + node_rule44 + send_safety54；日志 docs/测试日志_0.1.5.1.md、报告 docs/测试报告_0.1.5.1.md
- 全量（复审修复轮）：192 项全部通过（37.376s），历史记录保留
- 首轮 182 项日志与复审轮 192 项日志均完整保留（docs/测试日志_0.1.5.md）
- 旧 145 项全保留、不删除不跳过；4 处根本矛盾断言按书面豁免改写（见测试报告豁免表），其余原样；复审轮另有心跳回填/锁拒绝断言适配（见测试报告 9.4）
- compileall 通过；windows 原生平台冒烟通过（首轮，标题 0.1.5、正常关闭；复审轮 UI 无改动）；ZIP 解压复验见测试报告
- 详见 `docs/测试报告_0.1.5.md`（第九节复审修复轮）与 `docs/测试日志_0.1.5.md`

## Git（分支与完整 Commit ID）
- 分支：feature/TP-015-send-safety（基于 origin/develop=6a2b38f；main 未经审核不动）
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
1. **FIX01 轮提审（PR 仍为审核草稿，审核通过才合并 develop，发布时再合 main+Tag，不得提前合并）**。
2. Windows 真实桌面人工验收（核验界面交互、节点修改并发桌面观察、长时间运行）。
3. 真实发送方案设计：优先平台 API 幂等键；鼠标键盘模拟需发送存证+结果确认，needs_review 常态兜底；实现 send_with_key 与执行取消。
4. needs_review 积压提醒；外部平台 API 资料到位后实现真实 TaskSourceAdapter。
5. 授权服务器与客户端校验（一机一码/离线7天/防回拨）独立阶段开发。