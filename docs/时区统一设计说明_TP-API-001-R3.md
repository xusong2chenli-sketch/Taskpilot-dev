# 时区统一设计说明（TP-API-001-R3 §3，P1）

版本：0.1.8-R3 ｜ 分支：feature/TP-API-001-R3-hardening ｜ 基准：1a16933（R2 交付）
统一实现模块：`taskpilot/time_utils.py`（新增）
专项测试：`tests/test_tp001r3.py`（TimezoneTests，含三种系统时区子进程一致性验证）

## 1. R2 缺陷

两个真实适配器的 `_to_local_naive` 使用 `dt.astimezone()`（无目标时区参数）——
转换结果依赖**电脑系统当前时区**。同一接口时间在 UTC / Asia/Shanghai /
America/Los_Angeles 机器上会解析出不同的本地时间，调度与"下次执行"展示漂移。

## 2. 统一规则（任务书 §3 逐项）

**业务时区固定 Asia/Shanghai**（`zoneinfo.ZoneInfo`），不依赖系统时区。

| 输入形态 | 规则 |
|---|---|
| ISO-8601 带 offset（含 Z/z） | 按其 offset 解析 → `astimezone(BUSINESS_TZ)`（显式目标时区，绝不裸 astimezone()） |
| 无时区字符串 | 按平台文档/取证口径＝北京时间解释：墙钟不变，仅附加时区语义后归一格式（不做任何时移） |
| 空/None | 原样返回空串（引擎按既有空值策略处理） |
| 非法字符串 | 原样返回（引擎记格式错误，不猜测、不静默改值） |

无时区按北京时间解释的依据：hnwb OpenAPI 文档与 sxjob 第一阶段取证中，
无时区字段均为平台北京时间口径；sxjob `created_at/updated_at` 带 Z 为 UTC
例外——带时区一律按其 offset 解析，不受该假设影响。如后续真实取证推翻，
只改 `time_utils` 一处（集中管理）。

### 2.1 Windows tzdata 回退

Windows 无系统 tzdata 且未安装 tzdata 包时 `ZoneInfo("Asia/Shanghai")` 抛
`ZoneInfoNotFoundError` → 回退 `timezone(timedelta(hours=8), "Asia/Shanghai")`。
等效性依据：中国自 1991 年起不实行夏令时，Asia/Shanghai 恒为 UTC+08:00，
对业务日期（当前及历史存量）与 ZoneInfo 结果完全一致。

### 2.2 内部存储与兼容策略（防历史漂移）

- 内部存储沿用既有 naive 格式 `%Y-%m-%dT%H:%M:%S`，但语义**固定为
  Asia/Shanghai 墙上时间**；展示层直接使用存储值，无需再转换。
- **零迁移**：不改 SCHEMA_VERSION（仍 6）、不改列类型、不批量改写历史数据。
  既有数据本就产生于 Asia/Shanghai 环境（用户机器时区），语义标注后不漂移。
- `to_business_iso(value)` 提供带 +08:00 的 ISO 输出，供追溯字段/报告使用
  （内部优先带时区口径的对外表达）。
- 调度比较：scheduler 的 now/cutoff 统一 `business_now()` 口径；测试注入的
  naive now 视为上海墙钟（与存储语义一致）。

## 3. 接线清单（datetime.now() 全盘点）

| 位置 | 处理 |
|---|---|
| real_api_adapter / sxjob_api_adapter `_to_local_naive` | 委托 `to_business_naive` |
| mock_api_adapter `to_local_naive` | 同上（旧测试 +08:00→09:00 断言仍过） |
| scheduler `local_now_str` / cutoff / now | `business_now_str` / `business_now` |
| node_service / task_group_service / group_mapping_service / api_config_service（last_sync_at）/ repository.py:406 / send_authorization（_now_str、abort_inflight）/ review_service 两处 / sync_service synced_at 两处 | 统一业务时钟口径 |
| dashboard_page 今日日期 | `business_now().strftime("%Y-%m-%d")` |
| migrations.py:54 | **不动**（迁移时间戳非业务口径，记录于本文档） |

租约/心跳的内部时距计算（review_service/send_authorization）两侧同时钟自洽，
统一口径后不改变相对时序语义。

## 4. 测试覆盖

- Z/z/±offset/空格分隔格式/无时区/空值/非法值逐形态断言；
- `to_business_iso` 带时区输出；`business_now` 偏移恒 +08:00、存储格式可解析；
- **系统时区无关性**：进程内 patch TZ 环境变量与 time.timezone 模拟
  UTC/Shanghai/LA，转换结果完全一致；另以子进程分别设 TZ 运行同一转换脚本，
  三组输出逐字节一致（Windows 下 TZ 不影响 fromisoformat，关键验证点是
  代码无系统时区依赖——显式目标时区＋固定业务时钟）。

## 5. 已知限制

- 真实 hnwb `push_start_at/delayed_time` 的时区口径待轮换 Key 后取证复核
  （#19 阻塞项）；当前按文档口径处理，取证推翻只改 time_utils。