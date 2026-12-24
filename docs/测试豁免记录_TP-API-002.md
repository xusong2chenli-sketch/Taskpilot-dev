# 测试豁免记录 — TP-API-002（hnwb 重试加固引发的既有测试调整）

日期：2026-12-24 ｜ 分支：feature/TP-UI-STD-002-ui004-redesign ｜ 关联：docs/development_tasks/TP-API-002_实现说明.md

TP-API-001-R3 的豁免记录（docs/测试豁免记录_TP-API-001-R3.md）保持原样不改动；本文件只记录 TP-API-002 本轮的夹具修订，编号续接。

## #8 hnwb 客户端新增退避重试后的既有测试夹具调整

### 背景

TP-API-002 为 `HnwbReadonlyClient` 新增 429/5xx/超时有上限指数退避重试（生产默认 `max_retries=3`，对齐 sxjob R3 §5 口径）。既有 hnwb 测试套件的故障注入均为"单次故障→断言错误分类/不重试放大"语义，默认重试会使部分用例语义漂移。

### 调整清单（最小化，全部断言保留不放宽）

1. **tests/test_real_api_tp001r1.py `RealApiStubBase.setUp`**：基类客户端显式 `max_retries=0`。
   - 理由：既有 429/500 单次故障用例断言"第一次请求即抛错、requests 不放大"；重试属性交由新专项 tests/test_tp_api_002.py 覆盖。与 R3 时 sxjob `SxjobStubBase` 显式 `max_retries=0` 完全同一先例口径。
2. **tests/test_real_api_tp001r1.py `ErrorMatrixTests.test_timeout_network`**：该用例客户端显式 `max_retries=0`。
   - 理由：断言"单次挂起→NETWORK 分类"；默认重试下首次超时会重试成功改变结果。"超时重试后成功"正向用例已在 test_tp_api_002.py `test_timeout_retry_then_success` 补齐。
3. **tests/test_tp001r3.py `test_two_platform_rate_limit_isolated`**：原断言 `assertFalse(hasattr(hnwb_client, "max_retries"))`（当时 hnwb 无重试实现）失效，修订为 `assertEqual(hnwb_client.max_retries, 3)` + `assertEqual(sx_client.max_retries, 1)`。
   - 理由：本用例验证的是"两平台客户端实例配置互不串扰"，非"hnwb 永远没有该属性"；修订后验证目标不变且与加固后的现实一致。

### 明确不调整（已实测原样通过）

- r1/r2 既有 AUTH 类用例（401/403/90002）：AUTH 不重试，行为不变。
- r1/r2 FORMAT 类用例（badjson/notdict）：FORMAT 不重试，行为不变。
- r2 `test_worker_sxjob_failure_not_affect_hnwb` 等 hnwb 故障注入用例：`arm("500", times=999)` 持续故障下重试耗尽仍失败，语义不变。
- r2 `DualPlatformTests`：hnwb 适配器构造未传 max_retries（取默认 3），其故障均为持续型或 AUTH/FORMAT 型，不受影响（已实测）。

### 验证记录

- tests.test_tp_api_002：**23/23 OK**。
- 受影响四套件（test_tp001r3 + test_real_api_tp001r1 + test_real_api_tp001r2 + test_tp_set_001）：**249/249 OK**（149.4s）。
- 全量 917 项中 4 项失败均为 UI 工作区遗留断言（与本轮无关，见实现说明 §三遗留问题）。
