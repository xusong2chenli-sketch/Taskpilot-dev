# OpenAPI 接口映射说明（TP-API-001-R1 / 0.1.8-R1）

日期：2026-12-22 ｜ 分支：feature/TP-API-001-mock-platform-api

## 0. 接口依据与验证状态（必读）

- OpenAPI 根地址：`https://www.hnwb.net/openapi`（任务书给定）。
- **本环境仍未获得完整 OpenAPI JSON**：项目全文检索与历史会话均无该文件，上一轮已正式请求提供（连同只读 API Key）。本轮接口清单、参数与字段依据＝任务书 §二/§三给定内容＋无 Key 公开探测。
- 公开探测证据（2026-12-22，无 Key）：
  - `GET https://www.hnwb.net/openapi/` → HTTP 200，正文 `{"code":90002,"message":"密钥验证失败"}`。证明网关存在、鉴权在业务码层（HTTP 状态之外的 `code` 字段）。
  - `GET https://www.hnwb.net/pages/jobs/detail` → 被兜底路由重定向回网站首页（HTTP 200 但内容为首页），**不是普通浏览器可直接打开的页面**，疑为小程序路径。
  - 首页职位链接实测格式 `https://www.hnwb.net/job/{数字ID}`（如 `/job/2286`），浏览器可直接打开。
- **凡标注"待真实验证"的条目，均未用真实响应确认，禁止据此宣称真实 API 验证完成。** 本地桩测试（84 项）验证的是适配器对"任务书所述响应形状"的处理逻辑，不是真实平台行为。

## 1. 鉴权与安全

| 项 | 实现 |
|---|---|
| 鉴权头 | `X-Api-Key: <Key>`（HnwbReadonlyClient._get 统一注入，另带 `Accept: application/json`） |
| Key 禁入 URL | 是。Key 只出现在请求头；URL 仅含业务参数 |
| Key 存储 | Windows DPAPI（CryptProtectData，当前用户范围，ctypes 调用 crypt32），base64 落盘 app_settings；`key_encrypted=True` 标记 |
| DPAPI 不可用/失败 | 回退明文存储并置 `key_encrypted=False`，UI 明确提示明文风险（掩码≠加密） |
| 解密失败 | 返回空 Key＋`key_decrypt_failed=True`，UI 提示重新保存；绝不把密文当 Key 使用 |
| Key 禁入日志/异常/截图/报告/Git | 是。异常文案不含 Key；`_redacted_raw` 脱敏顶层与嵌套 raw 中 api_key/apikey/token/secret/password/authorization；测试用虚构 Key |
| 请求方法 | 仅 GET（本阶段只读）。客户端无 POST/PUT/DELETE 路径；桩服务对非 GET 一律 405 |

## 2. 接口映射总表

| 接口 | 客户端方法 | 用途 | 参数 | 验证状态 |
|---|---|---|---|---|
| GET /wxb-task/list | `task_list(limit=20, offset=0, order=None)` | 任务列表 | limit/offset/order（文档描述，schema 未完整声明） | ⚠️待真实验证（分页语义按"返回条数<limit 即末页"保守实现，上限 1000 页防死循环） |
| GET /wxb-task/detail?id= | `task_detail(id)` | 任务详情（messages/remark/job_ids/extra_job_ids/statistics） | id（必填，空 ID 拒绝且不发请求） | ⚠️待真实验证（messages 内部结构无真实样例，见《messages结构说明》） |
| GET /qwb/group-list | `group_list()` | 外部群列表 | 无（待真实验证是否有分页） | ⚠️待真实验证 |
| GET /qwb/group-label/list | `group_label_list()` | 群标签 | 无 | ⚠️待真实验证 |
| GET /job/info | `job_info(id)` | 职位信息 | id（必填，空 ID 拒绝且不发请求）；**参数名以 OpenAPI 实际定义为准，待核对** | ⚠️待真实验证 |
| GET /wxb-task/list?limit=1 | `health_check()` | 连接探测（只读） | limit=1 最小化请求 | 探测成功→connection_state=connected_verified（唯一升级入口）；失败不升级 |

页面路径 `/pages/jobs/detail` **不是 API**，不在客户端实现；链接生成见《职位详情页面链接验证报告》。

## 3. 响应包络与错误分类

- 成功包络：HTTP 200＋JSON dict。列表提取 `extract_list_payload`：依次尝试候选键 `data/list/rows/items/tasks/groups/labels`，data 为 dict 时再试内层 `list/rows/items/records/data`；均不命中 → SyncError FORMAT（保守拒绝，不猜测结构）。
- 业务码在 HTTP 层之外：`code` 为 int 且非 0 时——`90002`（密钥验证失败，已实测）→ AUTH；其他非 0 非 200 → SERVER（保守，未知业务码不猜测语义）。`code=200` 视为成功。
- HTTP 错误映射：401/403 → AUTH；429 → SERVER（文案含"HTTP 429：平台限流"）；其他 HTTPError → SERVER。
- 网络层：超时/URLError/OSError → NETWORK；坏 JSON/非 dict 响应 → FORMAT。
- 所有异常文案不含 Key、不含完整 URL 查询串。

## 4. 任务列表字段映射（/wxb-task/list → ExternalTask 标准对象）

| 平台字段（任务书给定） | 内部字段 | 规则 |
|---|---|---|
| id | external_task_id | 字符串化，去重键 |
| title | title | 原样 |
| wxid | wxid | None/空保留原值（同步引擎按空值拒绝，不猜测归属） |
| to_wxids[0] | group_name | **仅作线索**：外部群标识≠本机企微群名，须经 GroupMappingService 人工映射 |
| send_time（或 scheduled_at） | scheduled_at | 带时区 ISO → 本地 naive（`YYYY-MM-DDTHH:MM:SS`）；无法解析→格式错误单条跳过不丢批 |
| status | status | 经 EXTERNAL_TO_LOCAL 保守映射；未知→paused＋sync_error"未知外部状态…按安全策略暂停" |
| created_at / updated_at | external_created_at / external_updated_at | 原样保留；to_record() 输出键名为 created_at/updated_at（既有约定） |
| 其余全部字段 | record["raw"] | 原始保留；入库前 `_redacted_raw` 剔除顶层与 raw 内凭据键 |

- RealApiAdapter：`name="real"`、`simulated=False`、`supports_incremental=False`（增量语义未经真实验证，不宣称支持；`last_max_updated_at=None` 不推进游标）。
- 空 Key 防护：适配器与客户端 Key 均为空时 fetch_tasks 直接抛 SyncError FORMAT"真实平台 API Key 未配置"，**零网络请求**。
- 单条坏记录（非 dict/缺字段）不丢整批，记入 errors。

## 5. 群列表/群标签字段映射（GroupMappingService）

| 平台字段 | 缓存标准字段 | 说明 |
|---|---|---|
| id | id | 原样 |
| chat_id | chat_id | **映射键**（to_wxids 中的标识体系） |
| name | name | 外部群名称（展示用，不自动等同本机群名） |
| owner / owner_name | owner / owner_name | 群主 |
| total | total | 人数 |
| labelList | labels | dict 取名称、字符串原样；其他类型忽略 |

- 缓存存 app_settings 单键 `external_group_mapping`（groups/labels/cached_at/mappings/operation_log），零数据库迁移。
- `set_mapping(chat_id, 实际群名)` 两侧必填、覆盖记旧值、operation_log 留痕（上限 200）；`resolve_chat_id` → (群名|None, "mapped"/"unmapped")，**绝不自动关联**。
- 拉取不自动生成任何映射（专项测试断言）。

## 6. /job/info 字段映射

见《job_info字段映射表_TP-API-001-R1.md》（含"待验证"标注与候选键说明）。

## 7. 架构分层（任务书 §六）

```
HttpMockApiAdapter（模拟，保留不动） ─┐
RealApiAdapter + HnwbReadonlyClient ─┴→ ExternalTask 统一标准对象 → SyncService → SQLite → UI
JobInfoService（/job/info 获取+职位ID解析） → JobInfo 标准对象
JobDetailUrlBuilder（URL 规则集中管理）
JobMessageBuilder（模板可配置，存 app_settings）
GroupMappingService（chat_id 映射+群/标签缓存）
```

未来接口地址/鉴权/字段变化只改 Adapter 与映射层，UI、SQLite、调度器不感知。