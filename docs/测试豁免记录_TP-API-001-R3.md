# 测试豁免记录 — TP-API-001-R3（0.1.8-R3）

日期：2026-12-23
分支：feature/TP-API-001-R3-hardening
依据：docs/development_tasks/TP-API-001-R3.md §4（hnwb 数字状态映射核对）

## 一、豁免原则（沿用 R2 先例）

- 旧测试**不删除、不放宽安全断言**；仅当任务书新语义与旧断言直接冲突时做**最小调整**，并在此书面记录。
- 调整前后断言逐条对照，冲突原因引用任务书条款。
- 其余全部旧测试保持原样，全量回归必须通过。

## 二、本次调整的两处旧测试（tests/test_real_api_tp001r2.py）

### 1. test_map_real_status_table（原 623–639 行）

**原断言（R2）：**
- 数字 1/2/4/5/6/7 → 全部 `paused`，reason 含「语义待验证」；
- 3 → `sending`，reason 含「推送中」「不得当作等待任务再次发送」；
- 99 → `paused`＋「未知平台数字状态 99」；空串 → `paused`＋「平台任务状态为空」；
- `"3"` 与 `3` 结果一致；`"completed"` 透传。

**冲突原因：** R2 阶段用户 OpenAPI 数字状态语义未核实，按保守策略全部暂停。R3 任务书 §4 给出**用户 OpenAPI 权威语义**：1 创建中、2 等待中、3 推送中、4 已完成、5 已取消、6 已超时、7 重推中，并明确要求「不得无理由永久冻结等待态」「终态不入可发送队列」。旧断言与新映射表直接冲突，必须调整。

**新断言（R3）：**
- 1→`paused`（reason 含「创建中」「状态待核验」，非永久冻结：重复同步随平台推进更新）；
- 2→`pending`（等待发送语义，reason 为空；实际执行仍受 wxid 精确匹配/单群人工映射/消息生成/时间校验/发送守卫约束）；
- 3→`sending`、7→`sending`（reason 分别含「推送中」「重推中」，均含「不得当作等待任务再次发送」；sending 不在标准映射内→本地 paused 不可调度）；
- 4→`completed`、5→`cancelled`、6→`stopped`（终态，reason 为空，不入可发送队列）；
- 99→`paused`＋「未知平台数字状态 99」＋「状态待核验」；空串/None→`paused`＋「平台任务状态为空」；
- 每个数字的字符串形式（"1"~"7"）与整数结果一致；`"completed"` 透传不变。

**安全边界不变：** 未知/空值 fail closed；终态复活由 repository.apply_external_status 的 allowed_from 保护（另见新增回退跳变专项测试 tests/test_tp001r3.py）。

### 2. test_numeric_status_1_2_4_7_engine_paused（原 641–650 行）

**原断言（R2）：** 数字 1/2/4/5/6/7 六条任务经引擎入库后全部 `paused`，sync_error 含「语义待验证」。

**冲突原因：** 同上。另注意本例夹具 make_task_record 默认 to_wxids=["wrR1ChatA","wrR1ChatB"]（双群）且基类未配置人工映射 → 适配器产生「多群任务…待人工确认」force_paused_reason，仅对 pending 生效。

**新断言（R3）：**
- 1→本地 `paused`（external_status=paused；sync_error 含「状态待核验」）；
- 2→pending 被多群未映射强制 `paused`（external_status=pending；sync_error 含「多群任务」）；
- 4→`completed`、5→`cancelled`、6→`stopped`（终态不被 force_paused 覆盖，external_status 同值）；
- 7→本地 `paused`（external_status=sending，平台在途不得再发）。

### 3. sxjob 退避重试引入后的三处夹具调整（tests/test_real_api_tp001r2.py，R3 §5）

**背景：** R3 §5 要求 sxjob 客户端对 429（尊重 Retry-After）/5xx/连接与读取超时做有上限指数退避＋抖动重试（生产默认 max_retries=3、backoff_base=0.5、backoff_cap=8.0）。既有故障注入测试均为"单次故障→立即抛错"语义，重试会在第二次请求恢复成功，导致 5 项旧测试失败（test_http_429_rate_limit / test_http_500_server / test_timeout_network / test_error_message_no_key_leak / test_worker_sxjob_failure_not_affect_hnwb）。

**调整（最小化，断言全部保留不放宽）：**
1. SxjobStubBase.setUp 基类客户端：`SxjobReadonlyClient(..., max_retries=0)` —— 保留"单次故障→错误分类"测试语义；错误分类断言（AUTH/SERVER/NETWORK/FORMAT 与消息片段）一字未改。
2. test_timeout_network 局部客户端：同样显式 `max_retries=0`。
3. test_worker_sxjob_failure_not_affect_hnwb：故障注入 `arm("500")` → `arm("500", times=999)`（持续故障），确保重试耗尽后仍失败——隔离测试意图（一个平台故障不拖垮另一平台）不变，hnwb 正常入库断言不变。

**生产默认行为不受测试夹具影响**；重试/退避/Retry-After/重试耗尽的专项测试在 tests/test_tp001r3.py 新增覆盖（含真实重试成功、耗尽抛错、429 带 Retry-After、超时重试、AUTH/FORMAT 不重试）。

### 4. hnwb 列表页间节流引入后的一处夹具调整（tests/test_real_api_tp001r1.py，R3 §5）

**背景：** R3 为 RealApiAdapter 新增 `list_interval=0.2` 构造参数（列表分页页间节流，与既有 detail_interval 对齐；生产安全默认，防止短时间密集翻页）。R1 夹具 RealApiStubBase.make_adapter 原只显式 `detail_interval=0`，新参数默认 0.2s 会使多页测试每页额外等待。

**调整（最小化，断言全部保留不放宽）：** make_adapter 显式追加 `list_interval=0`——与 detail_interval=0 同一先例口径（测试免间隔等待），全部断言一字未改。列表节流行为专项由 tests/test_tp001r3.py 覆盖（sxjob request_interval 可配专项同口径）；生产默认 0.2s 不受夹具影响。

### 5. sxjob 重复页判定口径说明（产品实现细化，非测试豁免）

R3 §5 要求"重复页检测"。实现口径：**相邻满页的完整 ID 序列一致**才判定为平台分页未前进（FORMAT 错误终止）；仅首条 ID 相同不判重复页——跨页个别重复 ID 由去重逻辑跳过＋告警，避免误杀正常数据。专项测试 tests/test_tp001r3.py 同时覆盖整页重复（repeat_full 模式）与跨页个别重复 ID（dup_ids 模式）两条路径。此为实现细化说明，无旧测试调整。

## 三、明确不调整的相邻测试（新表下原样通过，已实测）

- test_status_3_engine_paused_not_resend：3→sending→本地 paused，sync_error 含「推送中」——不变。
- test_status_string_3_same_as_int：字符串 "3" 与整数 3 一致——不变。
- test_unknown_numeric_status_paused：99→paused＋「未知平台数字状态 99」——文案保留，不变。
- test_empty_status_paused：空串→paused＋「平台任务状态为空」——文案保留，不变。
- test_terminal_status_not_overridden_by_force_paused："completed" 字符串终态不被覆盖——不变。
- R1 test_unknown_external_status_paused / test_known_status_mapping：字符串未知/已知状态路径未改动——不变。

## 四、验证记录

- 调整当日运行：tests.test_real_api_tp001r2 + test_real_api_tp001r1 + test_mock_platform_api + test_api_sync 共 **307 项全部通过**（145.2s，原始输出见交付测试日志）。
- compileall 干净。
- 全量回归与新增专项（1~7/未知/null/字符串数字/回退跳变）在 #18 阶段统一重跑留档。

## 五、关联文档

- docs/状态映射核对说明_TP-API-001-R3.md（映射表逐项依据与安全策略，#18 交付）
- docs/development_tasks/TP-API-001-R3.md §4（任务书权威语义）