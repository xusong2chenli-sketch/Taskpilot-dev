# hnwb 数字状态映射核对说明（TP-API-001-R3 §4，P1）

版本：0.1.8-R3 ｜ 分支：feature/TP-API-001-R3-hardening ｜ 基准：1a16933（R2 交付）
实现位置：`taskpilot/adapters/real_api_adapter.py`（REAL_STATUS_MAP / map_real_status）
专项测试：`tests/test_tp001r3.py`（StatusMappingR3Tests / StatusRegressionGuardTests）
旧测试最小调整豁免：`docs/测试豁免记录_TP-API-001-R3.md`

## 1. 语义依据（权威来源）

用户提供的 hnwb OpenAPI 枚举语义（任务书 §4 原文确认）：

> 1 创建中 ｜ 2 等待中 ｜ 3 推送中 ｜ 4 已完成 ｜ 5 已取消 ｜ 6 已超时 ｜ 7 重推中

R2 因语义未核实把 1/2/4~7 全部保守 paused（"语义待验证"）。R3 按确认语义
逐项修订。**真实报文级复核仍待轮换 Key 后取证（#19），本表依据为 OpenAPI
文档语义，不以桩测试冒充真实验证。**

## 2. 映射表（逐项核对结论）

| 平台状态 | 语义 | 外部标准态 | 本地落点 | 依据与安全策略 |
|---|---|---|---|---|
| 1 | 创建中 | paused | paused | 平台尚未就绪，"状态待核验"暂不调度；**非永久冻结**——重复同步路径经 apply_external_status 条件更新随平台推进（paused 在 allowed_from 内） |
| 2 | 等待中 | pending | pending（守卫全保留） | 平台等待发送＝可调度语义，不再无理由冻结；实际执行仍须通过 wxid 精确匹配、单群人工映射、消息生成、时间校验、发送守卫；真实发送禁用不变；多群未映射 force_paused 仍落 paused |
| 3 | 推送中 | sending | paused（不可调度） | sending 不在 EXTERNAL_TO_LOCAL 标准五态 → initial_local_status 落 paused＋说明；reason 保留"推送中""不得当作等待任务再次发送"；在途任务 apply_external_status 不打断 |
| 4 | 已完成 | completed | completed | 终态，不入可发送队列；allowed_from 保护禁止复活 |
| 5 | 已取消 | cancelled | cancelled | 终态，同上 |
| 6 | 已超时 | stopped | stopped | 终态语义不可调度；stopped→completed 允许（平台超时后确认完成是推进而非复活为可执行） |
| 7 | 重推中 | sending | paused（不可调度） | 同 3：平台在途重推，本地绝不再次发送 |
| 未知数字（如 99/-1/0） | 未确认 | paused | paused | fail closed："未知平台数字状态 N：状态待核验"（保留 R2 文案兼容旧断言） |
| 空/null/空白 | 未确认 | paused | paused | "平台任务状态为空：状态待核验"（保留 R2 文案） |
| 字符串数字（"3"） | 同数字 | 与 int 完全一致 | 同 | map_real_status 先 int() 归一 |
| 字符串状态（completed 等） | 标准/未知 | 透传（小写） | 由 ExternalStatusService 统一映射（未知→paused） | R1 既有路径不变 |

## 3. 安全边界（不因语义确认而放宽）

- wxid 精确匹配/单节点规则、群映射人工确认、消息生成校验、发送守卫、
  防重复（dedup_key=platform:id）、真实发送禁用——全部保留，状态 2→pending
  只是解除"无理由冻结"，不绕过任何守卫。
- 终态保护：repository.apply_external_status `allowed_from=("pending",
  "retry_wait","paused","stopped")`——completed/cancelled/sending/needs_review
  不被外部状态覆盖（回退跳变 4→2 不复活，专项测试覆盖）。
- needs_review 人工核验路径不变，不提供快捷重发。

## 4. 旧测试最小调整（书面豁免，不删除不放宽其余断言）

1. `test_map_real_status_table`（test_real_api_tp001r2.py）：按新表重写
   1~7 断言＋None/空值"状态待核验"断言；字符串透传与未知 99 断言保留。
2. `test_numeric_status_1_2_4_7_engine_paused`：改为逐状态 expected 字典
   （1→paused、2→pending 但多群未映射 force_paused 仍落 paused、4/5/6 终态、
   7→sending 落 paused），引擎入库断言强度不降低。
3. `test_status_3_engine_paused_not_resend` / `test_status_string_3_same_as_int`
   新表下仍原样通过，未改动。

豁免详情与理由见 `docs/测试豁免记录_TP-API-001-R3.md`。

## 5. 测试覆盖

- 1~7 逐个＋字符串数字一致性＋未知/null/空/空白 fail closed＋字符串透传；
- 3/7 reason 含"推送中/重推中"＋"不得当作等待任务再次发送"；
- initial_local_status("sending")→paused 不可调度；
- 回退跳变守卫：completed/cancelled 不被 pending 复活、paused→pending 允许、
  sending 不被 cancelled 打断、stopped→completed 允许；
- 引擎入库回归（R2 两处最小调整后全过）。

## 6. 已知限制

- 真实平台状态字段值形态（int/字符串）与枚举完整性待 hnwb 取证复核（#19）；
  取证若发现新状态值，按 fail closed 落 paused"状态待核验"，再修订本表。