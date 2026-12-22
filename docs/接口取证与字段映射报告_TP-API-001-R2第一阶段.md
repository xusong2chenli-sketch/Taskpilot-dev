# TP-API-001-R2 第一阶段：双平台只读取证与接口字段映射报告

- 日期：2026-12-22（Asia/Shanghai）
- 依据：`docs/development_tasks/TP-API-001-R2.md`（远程提交 6191f04，本地已快进合并）
- 分支：`feature/TP-API-001-mock-platform-api`
- 原始脱敏报文：`docs/evidence_TP-API-001-R2/`（5 份，含请求时间/HTTP 状态/耗时/脱敏响应体）
- sxjob 专项报告：`docs/sxjob_api_probe_report.md`

## 一、执行摘要

| 平台 | 取证结果 | 证据等级 |
|---|---|---|
| sxjob.net | ✅ 完成：文档端点＋职位列表＋分页边界＋order 共 4 次只读 GET 全部成功 | 真实响应已验证 |
| hnwb.net | ⛔ 阻塞：任务书给出的 OpenAPI URL 真实存在且受鉴权保护，无 Key 返回 HTTP 422＋code=90002「密钥验证失败」，按任务书规则立即停止 | 端点存在性已验证；业务接口未取证 |

**hnwb 阻塞项（需用户操作）**：请通过本机安全方式配置 hnwb.net 的只读 API Key（建议放入本机凭据存储或环境变量 `TASKPILOT_HNWB_API_KEY`，勿在聊天中发送）。此前聊天中暴露的 sxjob Key 建议轮换。

## 二、hnwb.net 取证详情

1. **重要更正**：R1 阶段曾报告「hnwb OpenAPI 文档不可获取」，当时测试的是 `https://hnwb.net/openapi.json`（SPA 兜底返回首页 HTML）。本轮按新任务书测试 **`https://www.hnwb.net/openapi/openapi.json`**：返回 HTTP 422、`application/json`、`{"code":90002,"message":"密钥验证失败"}`——**该文档端点真实存在且需要 X-Api-Key**，不是 SPA 兜底。此前「文档不存在」的结论就此更正。
2. 业务码 90002=密钥验证失败，与 R1 代码中 AUTH 分类一致（本轮真实复现）。
3. 无 Key 即停止，未尝试任何绕过；任务列表/详情/messages/群列表/群标签/职位信息**全部未取证**，messages 真实结构样例仍缺失。
4. 待 Key 到位后的取证清单（只读 GET）：
   - `/openapi/openapi.json`（带 Key，获取完整文档核对字段）
   - `/wxb-task/list`（最小 limit，验证分页 limit/offset/order）
   - `/wxb-task/detail?id=…`（取真实 messages 脱敏结构）
   - `/qwb/group-list`、`/qwb/group-label/list`
   - `/job/info`（参数名以文档为准）

## 三、sxjob.net 取证详情（摘要，全文见专项报告）

- 文档端点 `/openapi/openapi.json` 带 Key 可读；当前 Key 权限范围内**仅 `/job/list` 一个接口**。
- `/job/list` 是**职位列表**接口（非任务接口）：`{code:200, data:{limit, offset, order, total, list}}`；total=1143；limit/offset 真实验证生效；默认 order=["-id"]。
- 时间为 ISO8601 UTC（Z 后缀）；薪资 low/high 为字符串小数；`salary_display`/`work_type_value`/`edu_value` 为现成展示串；每条职位自带真实详情短链 `job_detail_url`。
- 任务/群/职位详情接口：**未发现证据，标记未实现**，不得复用 hnwb endpoint。

## 四、统一 DTO 字段映射表（第一阶段结论）

TaskPilot 统一内部对象以现有 `ExternalTask` 为基础。两平台分别适配后进入统一格式；唯一键 `(source_platform, external_id)`。

### 4.1 sxjob 职位 → 统一职位/消息对象（已验证字段）

| TaskPilot 字段 | sxjob 来源字段 | 转换规则 | 证据 |
|---|---|---|---|
| source_platform | 常量 `sxjob` | 平台命名空间 | 架构约定 |
| external_id | `id`（int） | 转字符串，dedup_key=`sxjob:{id}` | 实测 |
| job_title | `title` | 原样 | 实测 |
| salary_display | `salary_display` | 原样（平台已拼好） | 实测 |
| salary_low/high | `salary_low`/`salary_high` | 字符串→Decimal，单位元/月（salary_model=month） | 实测 |
| location | `address` | 原样 | 实测 |
| description | `content` | 原样（含换行全文） | 实测 |
| job_detail_url | `job_detail_url` | 原样使用平台短链，**不自行拼接** | 实测（链接打开行为未验证） |
| company_name | `company_name` | 原样（企业名，业务必需） | 实测 |
| external_created_at | `created_at` | UTC→Asia/Shanghai naive | 实测格式 |
| external_updated_at | `updated_at` | 同上 | 实测格式 |
| platform_status | `expired_status_code`＋`is_validated`＋`deleted_at` | 保守映射：deleted_at 非空→暂停；is_validated=0→暂停（待审核）；expired_status_code=1→可展示；其余值→安全暂停记原因 | 部分枚举未取证 |
| wxid | 本机节点配置 | 单节点规则不变，精确匹配 | 架构约定 |
| group_name / scheduled_at | 无平台来源 | 留空＋待人工配置（sxjob 无任务/群接口） | 取证结论 |
| message | JobMessageBuilder 生成 | 用 title/salary_display/address/content/job_detail_url | 待第二阶段实现 |

**不入统一对象**（敏感或平台内部）：contact_name/contact_mobile/contact_phone/contact_email/qq/ip/user_id/child_user_id/admin_id/manager_* 等，入库前递归剔除。

### 4.2 hnwb 任务 → ExternalTask（沿用 R1 映射，⚠️全部待真实取证复核）

| TaskPilot 字段 | hnwb 来源字段 | 状态 |
|---|---|---|
| external_id / title / wxid | id / title / wxid | ⚠️待验证（依据任务书字段清单） |
| task_type | type（1=群任务，2=客户任务暂不支持） | ⚠️待验证 |
| to_wxids_list | to_wxids 逗号拆分 | ⚠️待验证 |
| scheduled_at | push_start_at | ⚠️待验证（时区口径未确认） |
| platform_status | status 数字 1–7 | ⚠️映射表待 OpenAPI 描述核对；status=3 推送中不得再发送 |
| message | 详情 messages 解析→职位 ID→/job/info→模板 | ⛔阻塞：真实 messages 样例缺失 |
| delayed_time | 含义未核实 | 不纳入调度（任务书明令） |

## 五、双平台架构确认（对应任务书 §3 与用户 8 条要求）

1. 独立 Adapter：`RealApiAdapter`（hnwb）＋新建 `SxjobApiAdapter`（sxjob，第二阶段实现，仅职位列表）。
2. 独立配置/密钥/同步状态/错误状态：按平台分键存储。
3. 唯一键含平台命名空间：`dedup_key = f"{platform}:{external_id}"`，相同数字 ID 跨平台不冲突。
4. 群映射按平台隔离命名空间；sxjob 无群接口→其群映射功能标记「未接入」。
5. 平台 A 故障不阻断平台 B（逐平台 try/except 隔离）。
6. DPAPI 失败 fail closed（新任务书 §3.7 收紧：禁止明文降级，真实模式禁用并报错）——第二阶段需修改 R1 的明文回退行为。
7. 单节点 wxid 规则不变。

## 六、证据文件清单

| 文件 | 内容 |
|---|---|
| evidence_TP-API-001-R2/sxjob_01_openapi_doc.json | sxjob OpenAPI 文档真实响应（脱敏） |
| evidence_TP-API-001-R2/sxjob_02_job_list_min.json | 职位列表 limit=2 样例（联系人/IP 已移除） |
| evidence_TP-API-001-R2/sxjob_03_job_list_lastpage.json | 末页边界 offset=1142 样例 |
| evidence_TP-API-001-R2/sxjob_04_job_list_order.json | order=-id 验证样例 |
| evidence_TP-API-001-R2/hnwb_01_openapi_doc_nokey.json | hnwb 无 Key 422/90002 真实错误响应 |

## 七、下一步

1. **等待用户本机配置 hnwb Key** → 完成 hnwb 五接口取证与 messages 真实样例 → 修订 4.2 表。
2. sxjob 依据本报告的已验证 schema 进入第二阶段开发（仅职位列表查询接入）。
3. 第一阶段本地已改的 sync_service.py / real_api_adapter.py（R2 P0 代码）保留在工作区，待取证复核后编译测试，不在本阶段提交。