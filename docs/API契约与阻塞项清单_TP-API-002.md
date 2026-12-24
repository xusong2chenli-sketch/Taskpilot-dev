# TP-API-002 接口契约与阻塞项清单

- 任务编号：TP-API-002（总任务书 TP-ROADMAP-001 §73-77 阶段 7）
- 分支：feature/TP-UI-STD-002-ui004-redesign
- 盘点日期：2026-12-23
- 结论口径：**未获得的接口信息列为阻塞项，不得猜测实现**（任务书 §75/§77 硬性要求）

## 1 契约完备度总表（11 项 × 2 平台）

证据等级：✅真实取证 / 📋任务书或文档给定（未经真实验证） / ⚠️推断待复核 / ⛔缺失（阻塞项）

### 1.1 hnwb.net（https://www.hnwb.net/openapi）

| 项 | 等级 | 说明与证据 |
| --- | --- | --- |
| URL | 📋 | 根地址+5 路径来自任务书（real_api_adapter.py:40,205-236）；端点存在性已验证（无 Key 探测 code=90002，docs/evidence_TP-API-001-R2/hnwb_01_openapi_doc_nokey.json） |
| HTTP 方法 | ✅ | 仅 GET，代码无写路径（OpenAPI接口映射_TP-API-001-R1.md:25,29-36） |
| 鉴权 | ✅ | 头名 X-Api-Key 已实测（sxjob_api_probe_report.md:22；不进 URL） |
| 请求参数 | 📋/⚠️ | limit/offset/order、detail?id、/job/info?id 均标待真实验证（OpenAPI接口映射…R1.md:31-35） |
| 分页 | ⚠️ | 仅"条数<limit 即末页"保守启发，无 offset 回显/total 证据（real_api_adapter.py:332-340） |
| 响应字段 | 📋/⛔ | 列表字段来自任务书清单；messages 真实结构缺失；extract_list_payload 候选键猜测（:254-267；接口取证…R2第一阶段.md:72） |
| 错误码 | ⚠️ | 仅 90002 实测；成功码口径冲突：代码把 200 视为成功（:198），文档另说 0——需真实样例裁定 |
| 限流 | ⚠️ | 仅识别 429，无退避重试（已知问题…R3.md:13） |
| 时间字段 | 📋 | push_start_at→scheduled_at、delayed_time 含义未核实仅透传（:453,472） |
| 唯一 ID | ✅ | id，dedup=hnwb:{id}（sync_service.py:283-288） |
| 增量策略 | ⛔ | supports_incremental=False，无 updated 过滤证据（:277-283） |

状态枚举 1–7 依据用户提供的 OpenAPI 说明（TP-API-001-R3.md:54-61→REAL_STATUS_MAP），**非真实响应取证**。

### 1.2 sxjob.net（https://www.sxjob.net/openapi）

| 项 | 等级 | 说明与证据 |
| --- | --- | --- |
| URL | ✅ | /openapi/job/list 已取证（sxjob_api_probe_report.md:13-38） |
| HTTP 方法 | ✅ | GET（同上） |
| 鉴权 | ✅ | X-Api-Key 头（probe_report:22） |
| 请求参数 | 📋 | limit/offset/order 已验证；筛选参数文档存在未逐个实测（:34,56-59） |
| 分页 | ✅ | limit/offset 真实生效（offset=1142 末条、total=1143，evidence_TP-API-001-R2/sxjob_01~04.json） |
| 响应字段 | ✅ | 包络 {code,data{limit,offset,order,total,list}}，字段全清单+敏感剔除（sxjob_api_adapter.py:44-49,70-75,238-246） |
| 错误码 | ⚠️ | 仅 90006 实测（单源）；90002 列 sxjob 鉴权码属跨平台推断（:46） |
| 限流 | ⚠️ | 429/Retry-After 为本地实现假设（:166-199） |
| 时间字段 | ✅ | ISO8601 带 Z（probe 报告） |
| 唯一 ID | ✅ | id |
| 增量策略 | ⛔ | 无 updated 过滤证据，supports_incremental=False（:277） |

仍缺（sxjob）：错误码全集、limit 上限、order 取值、expired_status_code 枚举、短链可达性、是否存在任务/群/详情接口、增量字段、只读联调授权。

## 2 现状：已有代码 vs §74 要求

- 真实调用形态已就绪：SxjobReadonlyClient/SxjobApiAdapter（真 urllib GET、退避重试、分页保护、白名单脱敏）；HnwbReadonlyClient/RealApiAdapter（真实 GET 代码路径就绪，从未带 Key 联调）。
- 独立配置已实现：分平台 config 键/默认地址（api_config_service.py:46-54）、DPAPI fail-closed（:145-168）。
- 独立故障处理已实现：逐平台 try/except（workers.py:95-108）、UI 分平台状态（main_window.py:1012-1063）、测试覆盖（test_real_api_tp001r2.py:982-1041）。
- 占位/推断：hnwb 无退避重试、无 offset 回显/重复页/max_records 保护（sxjob 已有）；hnwb extract_list_payload 候选键、/job/info 参数名、messages 解析规则均无真实样例。
- 公开网络检索（2026-12-23）：两平台均无公开接口文档，契约缺口只能由平台方/用户补齐。

## 3 本阶段可本地推进（无需新契约，全部本地可证）

1. hnwb 客户端可靠性对齐（HnwbReadonlyClient 增加有上限指数退避+Retry-After+抖动，仅对 429/5xx/网络类可重试错误；鉴权/格式类不重试；错误消息不含 Key）；
2. hnwb 分页保护对齐（RealApiAdapter.fetch_tasks：max_records 上限、offset 回显校验（响应含 offset 时才校验）、重复页检测、单页失败附部分进度诊断、不冒充全量成功）；
3. 契约文档模板化归档（本文件 §1 即十一项模板+证据等级）；
4. 脱敏样例归档口径：sxjob 用既有 evidence_TP-API-001-R2/sxjob_02~04；hnwb 无真实样例，如实留空不造数据；
5. 推断项收敛标注：sxjob BUSINESS_AUTH_CODES 中 90002 标注"跨平台推断待复核"；hnwb 成功码 200/0 口径冲突标注待真实样例裁定（代码保持现有保守行为，不擅改）。

## 4 阻塞项清单（等待用户提供/授权，未解除前不得宣称 API-002 完成）

### hnwb.net
- B-H1 只读 API Key（轮换后，经设置页 DPAPI 保存）
- B-H2 带 Key 的 openapi.json 完整文档
- B-H3 真实列表/详情/messages 脱敏样例（裁定分页语义、extract 键、messages 结构、成功码口径）
- B-H4 状态取值分布与 delayed_time/push_start_at 语义
- B-H5 错误码表与限流口径
- B-H6 增量过滤规则（若有）
- B-H7 真实平台只读联调授权

### sxjob.net
- B-S1 新 API Key（旧 Key 已泄露需轮换，已知问题…R3.md:8-9）
- B-S2 错误码全集与 90002 归属复核
- B-S3 limit 上限/order 取值/expired_status_code 枚举
- B-S4 短链可达性与是否存在任务/群/详情接口
- B-S5 增量字段（若有）
- B-S6 只读联调授权

### 共通
- B-A1 旧 Key 临时文件删除授权
- B-A2 真实企微发送授权（不在本阶段，属后续阶段）

## 5 验收口径

§77 交付要求：接口契约（本文件）、Adapter 实现（已有真实调用形态+本阶段可靠性加固）、脱敏请求/响应样例（sxjob 已归档/hnwb 阻塞）、分页/重复/断点/故障隔离测试（本地以桩服务器覆盖全部加固行为；真实平台维度随 B-H*/B-S* 解锁后补跑）。

真实外部联调完成前，本阶段状态为：**本地加固完成 + 真实接入挂阻塞**，不得标记"真实 API 接入完成"。
