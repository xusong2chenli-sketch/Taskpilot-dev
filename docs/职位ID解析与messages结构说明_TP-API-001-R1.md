# 职位 ID 解析规则与 messages 结构说明（TP-API-001-R1 / 0.1.8-R1）

日期：2026-12-22

## 1. messages 真实脱敏样例：⚠️未完成（阻塞项）

任务书 §二.2 要求"messages 是 JSON 字符串，必须先获取真实脱敏样例，分析内部结构后再实现解析，不得凭空猜测职位 ID 字段"。

**当前状态：真实脱敏样例尚未取得。** OpenAPI JSON 与只读 API Key 未到位（已正式请求），无法调用 `/wxb-task/detail` 获取真实 messages。因此：

- 本文档**不提供**伪造的"真实样例"；下方结构说明是解析器的**输入契约**（依据任务书给定的字段名），不是真实响应取证。
- 验收标准第 4 条（messages 结构有实际脱敏样例依据）与第 5 条（职位 ID 解析规则有证据）**标记为未完成**，待真实取证后补《messages脱敏样例》文档。
- 解析器按"只认明确命名键、不猜测"的保守策略实现，真实样例到位后如结构不符，只改解析层并补测试。

## 2. 解析输入契约（任务书给定字段）

`GET /wxb-task/detail?id=` 返回的任务详情 dict 中，与职位相关的字段：

| 字段 | 类型（任务书描述） | 解析行为 |
|---|---|---|
| job_ids | 数组（职位 ID 列表） | 顶层优先收集，逐项字符串化 |
| extra_job_ids | 数组 | 同上，与 job_ids 合并去重保序 |
| job_id | 单值 | 同上 |
| messages | **JSON 字符串** | `json.loads` 后递归扫描；非法 JSON → 明确错误"不是合法 JSON 字符串"；loads 结果类型非法 → "类型非法" |
| remark / statistics | — | 不参与职位 ID 解析（原样保留于详情） |

## 3. 解析规则（job_info_service.parse_job_ids_from_detail，已实现＋专项测试）

1. **只认明确命名键**：顶层 `job_id/job_ids/extra_job_ids`；messages 解析后的嵌套结构中只认 `job_id/jobId`（单值）与 `job_ids`（数组）。**任何无关 id 键（如 task id、user id、群 id）一律不取值、不猜测关联**。
2. 递归扫描 dict/list，去重保序（首次出现顺序即消息展示顺序）。
3. 顶层与 messages 同时存在时合并去重（顶层优先）。
4. 返回 `{job_ids, sources, errors}`：sources 记录每个 ID 的来源路径（可追溯）；errors 记录明确失败原因：
   - messages 非法 JSON → "不是合法 JSON 字符串"（不静默吞掉）；
   - messages 类型非法（非字符串非结构）→ "类型非法"；
   - 全部扫描后无 ID → "未发现职位 ID"（**明确记录解析失败，不随机取值**）。
5. 无 ID 时 `build_task_message` 直接 ok=False＋错误文案，不调用 /job/info、不生成消息。

## 4. 端到端链路（已实现）

```
任务详情(dict) → parse_job_ids_from_detail → job_ids
  → 逐个 GET /job/info（JobInfoService.fetch_job，失败逐条记录）
  → JobInfo 标准对象列表（raw 脱敏保留）
  → JobDetailUrlBuilder.build(job_id)（网页链接，集中管理）
  → JobMessageBuilder.build_for_task（模板填充，多职位拼接）
  → {ok, message, jobs, detail_urls, errors, simulated, parse}
```

任一环节失败：ok=False、message 为空、errors 逐条明确；已解析 job_ids 与已获取 jobs 保留供追溯，**绝不生成虚假职位内容**。

## 5. 测试覆盖（本地桩，非真实平台）

tests/test_real_api_tp001r1.py：JobIdParseTests 7 项（顶层/messages 嵌套/数组去重保序/非法 JSON/无关 id 不猜/类型非法/顶层优先）＋JobMessageTests 中 messages 字符串端到端用例。桩数据全部虚构脱敏。

## 6. 待真实取证清单（阻塞于用户资料）

- [ ] /wxb-task/detail 真实响应（脱敏）→ 确认 messages 内部结构与职位 ID 实际键名
- [ ] 分页参数 limit/offset/order 真实语义
- [ ] /job/info 参数名与字段全集
- [ ] /pages/jobs/detail 真实访问方式（小程序环境/登录态/参数名）