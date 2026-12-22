# /job/info 字段映射表（TP-API-001-R1 / 0.1.8-R1）

日期：2026-12-22

## 验证状态声明

**本表未经真实响应验证。** OpenAPI JSON 与只读 API Key 尚未到位（已正式请求），无法核对 `/job/info` 的实际参数名、必填条件与返回字段。下表"平台候选键"是代码中实现的**容错提取顺序**（`map_job_info`），不是已确认的真实字段清单；真实字段以 OpenAPI 实际定义为准，到位后只改映射层。禁止把本表当作真实接口核对完成的证据。

## 请求

| 项 | 当前实现 | 状态 |
|---|---|---|
| 方法/路径 | GET /job/info | 任务书给定 |
| 参数 | `id=<职位ID>`（空 ID 拒绝且不发请求） | ⚠️参数名待 OpenAPI 核对 |
| 鉴权 | X-Api-Key 请求头 | 已实现（网关 90002 实测存在） |
| 响应包络 | HTTP 200＋dict；`data` 内层 dict 优先作为职位记录 | ⚠️待真实验证 |

## 返回字段 → JobInfo 标准对象

| JobInfo 字段 | 平台候选键（按序取首个非空） | 规则 | 状态 |
|---|---|---|---|
| job_id | `id` → `job_id` | 字符串化；响应未回带 ID 时用请求 ID 兜底（并如实记录） | ⚠️待验证 |
| name | `name` → `title` | 原样保留平台文案 | ⚠️待验证 |
| salary | `salary` | **原样保留文案，不做数值解析/区间猜测** | ⚠️待验证 |
| location | `location` → `address` | 原样 | ⚠️待验证 |
| description | `description` → `intro` | 原样（模板摘要由使用方决定，不截断造假） | ⚠️待验证 |
| requirements | `requirements` → `requirement` | 原样 | ⚠️待验证 |
| simulated | — | 真实源恒 False；模拟源 True＋source_detail 标注 | 已实现 |
| source_detail | — | 记录接口路径/取证方式 | 已实现 |
| raw | 整个响应 dict | 剔除 api_key/apikey/token/secret/password/authorization 后保留，供追溯 | 已实现 |

任务书要求核对的"其他职位字段"（如联系方式、发布时间等）：**OpenAPI 未到位，无法列出，不凭空补充**；raw 保留全部原始字段，真实样例到位后按需扩展映射。

## 缺失与错误处理（已实现并测试）

- 核心字段（name/salary/location/description）空串视为缺失：`missing_fields()` 列出；消息中以"（未提供）"明确标注，**不虚构内容**。
- 职位不存在（业务码非 0）/接口失败（网络/鉴权/服务端/格式）：逐职位记录错误"职位 X 获取失败（kind）"；**任一职位失败则整条消息 ok=False，不产出部分消息、不静默丢失**；已获取的 jobs 仍保留供追溯。
- 多职位：全部生成后以分隔线拼接，顺序与 job_ids 一致（专项测试逐段断言对应关系）。

## 待办（阻塞于用户资料）

1. 提供 OpenAPI JSON → 核对参数名/必填/字段全集，修订本表并去掉"待验证"。
2. 提供只读 Key → 真实调用 /job/info 取脱敏样例，验证候选键命中情况。