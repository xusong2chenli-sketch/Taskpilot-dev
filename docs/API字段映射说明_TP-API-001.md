# API 字段映射说明（TP-API-001，0.1.8）

> 模拟 API 与真实 API 共用同一套 **TaskPilot 内部标准对象**（`taskpilot/models.py ExternalTask` 十字段）。真实平台字段名不同时，只改 `real_api_adapter.py` 的映射层；UI、调度器、数据库不跟随外部字段变化。**真实字段映射待 openapi.json，本文不猜测真实字段名。**

## 一、统一标准对象（ExternalTask 十字段）

| 标准字段 | 类型 | 说明 |
|---|---|---|
| external_task_id | str | 外部任务唯一编号（去重键，tasks.external_task_id UNIQUE） |
| title | str | 任务标题（显示名=external_task_id_title） |
| wxid | str/None | 任务所属节点（单节点精确匹配；None 保持 None，不擅自转空串） |
| group_name | str | 外部平台原始群名（不与企微实际群名自动等同） |
| message | str | 发送内容 |
| scheduled_at | str | 计划发送时间 |
| status | str | 外部状态（pending/paused/stopped/completed/cancelled；未知不转 pending） |
| source | str | 任务来源（HTTP 适配器固定 "mock_http"） |
| created_at | str | 外部创建时间（to_record() 映射自 external_created_at） |
| updated_at | str | 外部更新时间（增量游标与变更检测依据） |

## 二、模拟 API JSON → 标准对象 → 本地库

| 模拟 JSON 字段 | ExternalTask | tasks 表列 | 转换规则 |
|---|---|---|---|
| external_task_id | external_task_id | external_task_id | 直传；缺失→单条 skipped_format |
| title | title | title | 直传 |
| wxid | wxid | wxid | 直传（None 保持）；空/NULL/纯空格/不匹配拒绝导入 |
| group_name | group_name | group_name | 直传；缺失/空→skipped_format |
| message | message | message | 直传；缺失/空→skipped_format |
| scheduled_at | scheduled_at | scheduled_at | **ISO8601 带时区（+08:00/+0800）→ to_local_naive 转本地 naive "%Y-%m-%dT%H:%M:%S"**；normalize_scheduled_at 拒绝带时区输入，非法→failed 记原因 |
| status | status | external_status（+状态映射落 status） | 五态映射；未知→paused 不执行记异常 |
| —（适配器注入） | source="mock_http" | source | 标注模拟来源 |
| created_at | external_created_at | external_created_at | 原始带时区字符串保留（快照） |
| updated_at | external_updated_at | external_updated_at | 原始带时区字符串保留；游标比较用 |

- 转换入口：`HttpMockApiAdapter._map_record` → `ExternalTask.to_record()`；原始报文脱敏后存 `task_external_meta`（剔除 api_key/token/secret/password/authorization 等凭据字段）。
- 同步时间 `synced_at`、错误原因 `sync_error` 由 SyncService 写入。

## 三、时间与时区约定

- 模拟服务端：TZ=+08:00，输出格式 `%Y-%m-%dT%H:%M:%S%z`（+0800）；fixtures 原始 "+08:00" 在载入时经 `canonical_iso` 统一规范化，杜绝混合格式字符串比较错误。
- 增量游标：存原始带时区字符串（如 `2026-12-22T09:15:00+0800`），服务端"严格大于"比较。
- 本地 scheduled_at：naive 本地时间（沿用 0.1.0 以来约定）；带时区偏移的输入在 normalize_scheduled_at 层拒绝（先经适配器转 naive）。
- created_at/updated_at（本地库，UTC）与外部时间字段并存的历史语义不变。

## 四、状态映射（ExternalStatusService，0.1.6 框架沿用）

| 外部状态 | 本地处理 |
|---|---|
| pending | pending（可调度） |
| paused | paused（不启动新发送） |
| stopped | stopped（不启动新发送） |
| cancelled | cancelled（不启动新发送） |
| completed | completed（终态不覆盖） |
| 未知值 | **不转 pending**：置 paused+记异常 |
| sending 中收到暂停/停止/取消 | 一律转 needs_review，遵守既有发送保护（不改库假装停止） |

## 五、任务变更检测（本轮新增）

重复同步（external_task_id 已存在）时：
1. 外部状态变化 → ExternalStatusService 既有路径（状态日志）。
2. `updated_at` 推进且内容有差异 → `repository.apply_external_content_update`（单事务条件 UPDATE，白名单 title/group_name/message/scheduled_at；allowed_from=pending/retry_wait/paused/stopped；sending/needs_review/终态只记日志不更新）；统计键 `updated`。
3. **wxid 变更 → 不更新执行归属**；与本机节点不匹配则置 paused 记异常（kind="wxid_change"），单节点规则零回退。
4. 仅时间戳推进无内容差异 → 不更新（updated 不计数）。

## 六、真实 API 映射预留

`RealApiAdapter(base_url, api_key)` 占位：拿到 openapi.json 后在其中实现"真实 JSON 字段 → ExternalTask 十字段"映射与真实状态值→五态映射；SyncService/UI/数据库无需改动。缺失文档清单见《已知问题与下一步建议_TP-API-001》。
