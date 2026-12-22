# API 接口说明——TaskPilot 本地模拟平台（TP-API-001，0.1.8）

> **模拟专用声明：本文档全部接口为 TaskPilot 自定义的模拟约定，不是真实业务平台（hnwb.net 等）接口。**
> 真实平台的接口路径、鉴权、字段、分页、增量、状态值、错误码必须等正式 OpenAPI 文档（openapi.json）到位后在 `taskpilot/adapters/real_api_adapter.py` 中适配；不得把本服务接口当作真实接口宣称。hnwb.net OpenAPI 文档本轮实测不可获取（详见《交付报告_TP-API-001》与《已知问题与下一步建议_TP-API-001》）。

## 一、服务定位与数据流

- 独立包 `mock_platform/`（仓库根），**仅 Python 标准库**实现（http.server.ThreadingHTTPServer + sqlite3），不依赖 taskpilot，可单独启动。
- TaskPilot **不读取模拟服务内部数据库**，全部经真实 HTTP 请求通信：

```
模拟平台数据库(mock_tasks 表) → HTTP API → HttpMockApiAdapter(urllib 真实请求)
    → SyncService(校验/去重/状态与变更处理) → SQLite(tasks 等表) → UI
```

- 模拟平台自己的 SQLite 文件（`--db` 指定）与 TaskPilot 业务库完全分离。

## 二、启动方式

```powershell
# 命令行独立启动（默认端口 8765，自动载入 26 条 fixtures）
python -m mock_platform --host 127.0.0.1 --port 8765 --db mock_platform_data.sqlite3 --key <演示Key>
# 或 python -m mock_platform.server（等价入口）
# --key 省略时自动生成并打印演示 Key（tp-demo- 前缀，虚构，非真实凭据）
# --no-fixtures 可空库启动；--db :memory: 为内存库（测试用）
```

测试/冒烟中以 `MockPlatformServer(port=0, api_key=..., db_path=":memory:").start_background()` 随机端口启动，`base_url` 形如 `http://127.0.0.1:<port>`。

## 三、鉴权

- 请求头 `X-API-Key: <Key>`，服务端 hmac 恒定时间比较，精确匹配。
- `/health` 免鉴权；其余接口缺失/错误 Key → **401** `{"error":{"code":"unauthorized","message":"API Key 缺失或错误"}}`。
- 访问日志只记方法与路径，**绝不记录请求头（含 Key）**；错误 message 不含 Key。

## 四、接口清单（全部模拟专用）

| 方法 | 路径 | 说明 | 成功响应 |
|---|---|---|---|
| GET | `/health` | 健康检查（免鉴权） | 200 `{"status":"ok","service":"taskpilot-mock-platform","simulated":true,"note":"TaskPilot 本地模拟平台，不是真实业务平台"}` |
| GET | `/api/v1/tasks` | 任务列表：`page`（默认1）、`page_size`（默认10，1~100）、`updated_since`（增量，ISO8601，**严格大于**） | 200 `{"tasks":[…],"total","page","page_size","total_pages"}` |
| GET | `/api/v1/tasks/{external_task_id}` | 任务详情 | 200 `{"task":{…}}`；不存在 404 |
| POST | `/api/v1/tasks` | 新增任务（JSON 十字段） | 201 `{"task":{…}}`；重复 ID **409**；参数非法 400 |
| PUT | `/api/v1/tasks/{id}` | 修改任务（白名单：title/wxid/group_name/message/scheduled_at/status；`updated_at` 自动推进） | 200 `{"task":{…}}`；不存在 404；非法 400 |
| POST | `/api/v1/tasks/{id}/pause` | 暂停 → status=paused | 200 `{"task":{…}}` |
| POST | `/api/v1/tasks/{id}/resume` | 恢复 → status=pending | 200 |
| POST | `/api/v1/tasks/{id}/stop` | 停止 → status=stopped | 200 |
| POST | `/api/v1/tasks/{id}/cancel` | 取消 → status=cancelled | 200 |
| DELETE | `/api/v1/tasks/{id}` | **软删除（模拟专用）**：置 deleted 标记，列表/详情不再返回；真实平台删除语义待文档确定 | 200 `{"deleted":true,"note":"模拟专用软删除；真实平台删除语义待文档确定"}` |
| POST | `/api/v1/admin/fault` | **故障注入（模拟专用异常测试）**，见第六节 | 200 `{"armed":类型,"times":次数,"note":"模拟专用故障注入，非真实平台能力"}` |
| POST | `/api/v1/admin/reset` | **重置 fixtures（模拟专用）** | 200 `{"reset":true,"loaded":26,…}` |

- 排序：列表按 `(updated_at, external_task_id)` 稳定排序；软删除任务不出现在列表与增量结果。
- 统一错误响应：`{"error":{"code","message"}}`；未知路径 404。
- 时间：ISO8601 带东八区偏移，服务端输出统一 `%Y-%m-%dT%H:%M:%S%z`（如 `2026-12-22T09:15:00+0800`）；入库前经 `canonical_iso` 规范化，避免 "+08:00"/"+0800" 混合格式导致增量游标字符串比较错误。
- 状态枚举：`pending / paused / stopped / completed / cancelled`（模拟约定，真实平台状态值待文档）。

## 五、增量同步约定（模拟专用）

- `GET /api/v1/tasks?updated_since=<上次游标>`：只返回 `updated_at` **严格大于**游标的任务（等于游标不返回，防重复）。
- TaskPilot 侧：`HttpMockApiAdapter.supports_incremental=True`，`fetch_tasks(updated_since=游标)` 分页聚合（page_size=10，逐页拉取直至取完，上限 1000 页防死循环），记录本批原始带时区最大 `updated_at` 为 `last_max_updated_at`。
- SyncService：游标存 `api_config.incremental_cursor`（app_settings JSON，零迁移）；**HTTP 拉取成功即推进游标**——单条格式/校验失败（failed 计数）不阻塞游标（坏数据重拉不会变好，错误已逐条记录）；**整批拉取失败（SyncError：网络/HTTP 错误/坏 JSON）保留旧游标**下轮重拉；**节点未配置/修改中整批拒绝导入时也保留游标**（防节点就绪后永久漏拉），配合去重保证不丢任务、不重复入库。首次/游标空=全量。清空配置同时清游标。
- 增量重复返回（故障 duplicate_incremental 忽略游标返全量）时，TaskPilot 依靠 external_task_id 去重 + updated_at 比较保证幂等，不产生重复任务。

## 六、故障注入（POST /api/v1/admin/fault，模拟专用）

请求体 `{"type":"<类型>","times":次数(默认1),"hang_seconds":挂起秒数(仅timeout可选)}`；次数限定，用完自动复位；故障优先于业务处理生效。

| type | 表现 | TaskPilot 错误映射 |
|---|---|---|
| unauthorized | HTTP 401 | AUTH |
| forbidden | HTTP 403 | AUTH |
| not_found | HTTP 404 | SERVER |
| rate_limited | HTTP 429 | SERVER |
| server_error | HTTP 500 | SERVER |
| unavailable | HTTP 503 | SERVER |
| timeout | 挂起不响应（客户端超时放弃，连接关闭） | NETWORK |
| bad_json | HTTP 200 但返回非法 JSON | FORMAT |
| missing_field | HTTP 200，剔除页1首条任务的 wxid 字段 | 单条 skipped_format，不丢整批 |
| incomplete_page | HTTP 200，首页数据截断 | 按实际返回处理，统计如实 |
| duplicate_incremental | HTTP 200，忽略增量游标返回全量 | 去重+变更检测保证幂等 |

真实网络不可达（服务未启动/端口错误）→ urllib URLError → NETWORK；请求超时 → NETWORK。

## 七、TaskPilot 侧适配器与错误映射

- `taskpilot/adapters/mock_api_adapter.py`：`HttpMockApiAdapter(name="mock_http", simulated=True, supports_incremental=True)`，urllib.request 真实 HTTP；`health_check()` 文案"模拟平台可达……不是真实业务平台；真实接口未接入"（**不含"连接成功"**）。
- 错误映射：401/403→AUTH；其余 HTTPError→SERVER；超时/URLError/OSError→NETWORK；坏 JSON/结构错误→FORMAT。错误 message 不含 Key。
- `taskpilot/adapters/real_api_adapter.py`：`RealApiAdapter(name="real", simulated=False)` 占位，`fetch_tasks` 抛 NotImplementedError（提示提供 openapi.json）。**真实模式 UI 禁用，set_api_mode("real") 抛 ValueError。**
- 单条坏记录不丢整批；整批异常不清空本地任务；节点修改期间整批安全拒绝（既有机制保留）。

## 八、与真实 OpenAPI 的差异（待文档确认，不得猜测）

| 项 | 模拟约定 | 真实平台 |
|---|---|---|
| 接口路径 | /api/v1/tasks 等（自定义） | ⚠️待 openapi.json |
| 鉴权 | X-API-Key 头 | ⚠️待文档 |
| 字段名 | 十字段标准对象同名直传 | ⚠️待文档（映射层已预留） |
| 分页 | page/page_size/total_pages | ⚠️待文档 |
| 增量 | updated_since 严格大于 | ⚠️待文档 |
| 状态值 | 五态小写 | ⚠️待文档 |
| 错误码 | 401/403/404/409/429/500/503 | ⚠️待文档 |
| 删除语义 | 软删除（模拟专用） | ⚠️待文档 |
