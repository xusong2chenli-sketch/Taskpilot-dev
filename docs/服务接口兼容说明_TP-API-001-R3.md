# 共享 Service API 兼容说明 — TP-API-001-R3（0.1.8-R3）

日期：2026-12-23
分支：feature/TP-API-001-R3-hardening（基准 1a16933）
依据：docs/development_tasks/TP-API-001-R3.md §7——与 TP-UI-003 并行开发，调整共享 Service API 必须记录兼容方案并及时提交接口说明。
受众：TP-UI-003 开发线（feature/TP-UI-003-workbench-redesign-r2，基于 R2 稳定 Service API）与后续集成审核。

## 一、总结论

**R3 未删除、未重命名任何既有公开 Service/Repository 方法，未改变任何既有方法签名（全部新增参数带默认值）。** UI-003 按 R2 基线调用不受影响；两线合并时预计无接口冲突。以下为逐项变更清单与语义差异说明。

## 二、签名变更（全部向后兼容：新增可选参数）

| 类/函数 | R2 签名基础上新增 | 默认值 | 兼容性 |
|---|---|---|---|
| `RealApiAdapter.__init__` | `list_interval: float` | 0.2 | 既有调用不传即生效安全默认；测试可置 0 |
| `SxjobApiAdapter.__init__` | `request_interval: float`、`max_records: int`、`max_retries: int`、`backoff_base: float`、`backoff_cap: float` | 0.2 / 20000 / 3 / 0.5 / 8.0 | 同上 |
| `SxjobReadonlyClient.__init__` | `max_retries: int`、`backoff_base: float`、`backoff_cap: float` | 3 / 0.5 / 8.0 | 同上；`max_retries=0` 恢复 R2 单次请求语义 |

`SyncService`、`ApiConfigService`、`GroupMappingService`、`JobInfoService`、`NodeService`、`ExternalStatusService`、`TaskRepository` 的**全部既有方法签名不变**。

## 三、新增模块（纯新增，无既有依赖改动）

- `taskpilot/security_utils.py`：`normalize_key` / `is_sensitive_key` / `sanitize_payload(obj, keep_keys=None)` / `redact_credentials(obj)` / `sanitize_text(text)` / `safe_error_text(exc)`；常量 `CREDENTIAL_KEYS` / `PERSONAL_KEYS` / `MAX_DEPTH=64` / `MAX_STRING_LEN=8000` / `MAX_TEXT_LEN=4000`。
- `taskpilot/time_utils.py`：`BUSINESS_TZ`（Asia/Shanghai，无 tzdata 时固定 +08:00 回退）/ `STORAGE_FORMAT` / `business_now()` / `business_now_str()` / `to_business_naive(value)` / `to_business_iso(value)`。

## 四、保留导出（R2 兼容层）

| 名称 | 处理 |
|---|---|
| `sync_service.redact_sensitive(obj)` | 保留函数名/导出，内部委托 `redact_credentials`（语义等价强化：归一化键匹配；tuple→list、不改入参与 R2 一致） |
| `sync_service.SENSITIVE_KEYS` | 常量保留 |
| `sxjob_api_adapter.PERSONAL_SENSITIVE_KEYS` | 常量保留（实际剔除已升级为白名单模式） |
| `sxjob_api_adapter.strip_personal_fields(raw)` | 签名不变；行为升级为 `sanitize_payload(raw, keep_keys=SXJOB_JOB_KEEP_KEYS)` |
| `real_api_adapter.map_real_status(value)` | 签名不变，仍返回 `(mapped, reason)` 二元组；映射表按权威语义修订（见下） |

## 五、行为/数据语义差异（UI-003 展示层需知）

1. **状态映射修订**（docs/状态映射核对说明_TP-API-001-R3.md）：hnwb 数字 2→`pending`（R2 为 paused）、4→`completed`、5→`cancelled`、6→`stopped`、7→`sending`；1/未知/空仍 `paused` 但 reason 文案含「状态待核验」。**UI 按本地 status 字段渲染即可，无需感知数字映射**；终态集合扩大（completed/cancelled/stopped），UI 不应给终态任务提供重发入口。
2. **群缓存个人字段剔除**：`GroupMappingService` 缓存与 `get_config` 读出的群对象不再含 `owner`/`owner_name`（历史缓存读出时清洗）。UI 群主列应显示「已脱敏」或不展示；`id/chat_id/name/total/labelList` 保留。
3. **raw 快照字段减少**：任务/职位 raw 快照经递归脱敏＋白名单，个人字段与未知嵌套键不再存在。UI 不得假设 raw 中存在联系人/手机/IP 等字段；`wxid/to_wxids/chat_id/title/messages` 等业务键保留。
4. **错误文本已脱敏**：`last_sync_error`、worker `failed` 信号、`sync_now` error_text 等出口文本经 `sanitize_text`（敏感值→`[已脱敏]`/`[手机号已脱敏]` 等，超 4000 字符截断）。UI 直接展示即可，无需二次处理；不得反向"还原"。
5. **时间口径**：全部业务时间字符串固定 Asia/Shanghai 语义（naive 存储格式不变 `%Y-%m-%dT%H:%M:%S`，SCHEMA_VERSION=6 零迁移）。UI 今日统计/日期展示请用 `time_utils.business_now()`，勿用 `datetime.now()`（系统时区可能非上海）。
6. **sxjob 同步耗时可能变长**：页间节流＋限流退避重试属预期行为；单页失败整批不标成功，`last_sync_error` 含部分进度（已完成 N 页/获取 M 条/offset），UI 可原样展示。

## 六、集成核对清单（两线合并时）

- [ ] UI-003 未直接 import 被修订的内部函数（`_to_local_naive` 等私有函数已委托 time_utils，签名未变）。
- [ ] UI-003 新增只读 Service 与 R3 新增模块无命名冲突（security_utils/time_utils 为 R3 独有新增文件）。
- [ ] 合并后全量回归＝两线测试并集（R3 侧 622 项口径见测试报告）。
- [ ] 版本号冲突：R3=0.1.8-R3、UI-003=0.1.9，集成时由维护者定夺最终 APP_VERSION。