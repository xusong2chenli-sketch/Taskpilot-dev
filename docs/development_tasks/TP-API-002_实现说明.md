# TP-API-002 实现说明（hnwb 平台接入加固 + 契约盘点）

- 任务编号：TP-API-002（总路线 §73-77）
- 实施日期：2026-12-23 ~ 2026-12-24
- 分支：feature/TP-UI-STD-002-ui004-redesign（工作区本地开发，未提交 Git，按用户指令全部完成后统一提交）
- 状态：**本地加固完成；真实 API 联调挂阻塞**（依据总任务书 §75 与契约盘点结论，不得标记"真实 API 接入完成"）

## 一、本阶段交付内容

### 1. API 契约盘点（§74 要求）

`docs/API契约与阻塞项清单_TP-API-002.md`：十一项接口契约模板 × hnwb/sxjob 两平台逐格证据等级标注（✅真实取证 / 📋任务书给定 / ⚠️推断待复核 / ⛔缺失阻塞），并固化阻塞项清单 B-H1~B-H7（hnwb）、B-S1~B-S6（sxjob）、B-A1/B-A2（共通）。

WebSearch 核实（2026-12-23）：两平台均无公开可用的 OpenAPI 文档入口，真实联调必需材料（带 Key 的 openapi.json、脱敏真实样例、错误码表、限流口径、增量规则、只读联调授权）全部依赖平台方提供——**真实联调必须挂阻塞，本阶段只做可本地推进项**。

### 2. hnwb 客户端退避重试加固（对齐 sxjob R3 §5 同口径）

`taskpilot/adapters/real_api_adapter.py` — `HnwbReadonlyClient`：

- 新增 `max_retries=3 / backoff_base=0.5 / backoff_cap=8.0` 构造参数（生产安全默认）。
- `_get` 重写为有上限指数退避重试循环：仅 429 / 5xx / 网络超时/连接失败可重试；**AUTH（HTTP 401/403、业务码 90002）与 FORMAT（坏 JSON/非对象）一律不重试**（重试无意义且放大无效流量）。
- `Retry-After` 头优先（秒数形式；HTTP-date/非法回退指数退避）；超过 `backoff_cap` 直接放弃并在错误消息中提示，不傻等。
- 重试耗尽错误消息含尝试次数；随机抖动避免多客户端同步重试。
- 响应解析拆出 `_parse_payload`：业务码校验集中在内，未知业务码保守按 SERVER，不猜测语义。
- 成功码口径冲突（文档 code=0 vs 既有代码同时接受 200）已在 docstring 标注**待真实样例裁定**，本轮不擅改行为。

### 3. hnwb 分页保护对齐（sxjob R3 §5 同口径）

`RealApiAdapter`：新增 `max_records=20000`（与 sxjob 一致的保护上限），`fetch_tasks` 增加：

- 单页失败（客户端重试耗尽）→ 抛 SyncError 附**部分进度诊断**（已完成页数/已获取条数/offset），绝不返回部分列表冒充全量成功，本批不标记成功；
- offset 回显校验（响应回显整数 offset ≠ 请求值 → FORMAT；hnwb 分页语义待真实验证，仅在确实回显时校验）；
- 相邻满页整页 ID 序列重复 → FORMAT 终止（防死循环重复拉取）；
- 跨页重复 ID 去重跳过＋计数告警（不重复入库）；
- 记录数超 max_records → 明确报错，不静默截断；
- 既有页间 `list_interval` 节流保留。

### 4. 测试

- 新建 `tests/test_tp_api_002.py`：**23 项全部通过**。覆盖退避重试（429/5xx/超时重试后成功、Retry-After 遵守与超 cap 放弃、重试耗尽计数消息、AUTH/FORMAT/业务错误不重试、Key 不泄漏、实例隔离）、分页保护（正常多页、空页终止、offset 未前进、重复页、跨页去重、max_records 保护、单页失败部分进度诊断、分页错误不泄漏 Key）、断点续传契约（失败批次不入库不标记成功、已有任务不破坏、恢复后重同步引擎去重安全、supports_incremental=False 契约）。
- 夹具豁免修订（详见 `docs/测试豁免记录_TP-API-002.md`）：
  - `tests/test_real_api_tp001r1.py`：基类客户端与超时分类用例显式 `max_retries=0`，保留"单次故障→错误分类"断言语义，全部断言未放宽；
  - `tests/test_tp001r3.py`：`test_two_platform_rate_limit_isolated` 的 `assertFalse(hasattr(hnwb_client, "max_retries"))` 断言在 hnwb 获得重试属性后失效，修订为验证两平台客户端重试配置各自独立（hnwb 默认 3 / sxjob 显式 1）。
- 回归：受影响四套件（test_tp001r3 / test_real_api_tp001r1 / test_real_api_tp001r2 / test_tp_set_001）**249 项全部通过**。
- 全量：917 项，**4 项失败均为工作区遗留 UI/集成断言问题**（侧栏 210px、StatusCard `_icon_label`×2、license note 文案），与本轮 TP-API-002 修改文件完全不相交，列入遗留问题（见 §三），归 TP-UI 线整改处理。

## 二、验收口径（按 §75 逐条）

| 任务书要求 | 结论 |
|---|---|
| 接口契约盘点 | ✅ 完成（契约盘点文档，证据等级逐格标注） |
| 真实平台联调 | ⛔ 挂阻塞（无公开文档，材料依赖平台方；见阻塞清单 §4） |
| 可靠性加固（重试/分页保护） | ✅ 本地完成并有测试证据（模拟数据，非真实平台行为证明） |
| 断点续传/安全重试 | ✅ 引擎去重契约有测试证据；真实平台行为待联调验证 |
| 标记"真实 API 接入完成" | ❌ 禁止——本阶段状态为"本地加固完成＋真实接入挂阻塞" |

## 三、遗留问题

1. 全量回归 4 项失败为 UI 工作区遗留（UI-STD-002 视觉断言 210px/_icon_label 与当前工作区代码不符；test_tp_int001 license note 文案断言过期）——非本轮引入，待 TP-UI-006/最终验收阶段统一处理。
2. hnwb 成功码 0/200 口径、分页 offset 回显、增量规则均需真实样例裁定（阻塞项 B-H3/B-H5/B-H6）。
3. sxjob 新 Key 轮换（旧 Key 已泄露，阻塞项 B-S1）后才能做真实联调。

## 四、安全声明

本轮未触达真实平台（测试全部本地回环桩）；未新增任何写入调用；API Key 未写入源码/日志/文档；测试断言包含 Key 不泄漏检查。
