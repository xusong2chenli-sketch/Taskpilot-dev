# 旧测试调整书面豁免记录（TP-API-001-R2）

日期：2026-12-22 ｜ 分支：feature/TP-API-001-mock-platform-api ｜ 版本：0.1.8-R2

依据《开发协作约定》与既定约束：**旧测试不删除、不放宽**；与 R2 新语义冲突处只做最小调整，并在此逐项书面豁免。所有调整均以《TP-API-001-R2 任务书》（docs/development_tasks/TP-API-001-R2.md）为正式依据，未删除任何测试用例，未降低任何安全断言。

## 一、tests/test_api_sync.py（1 处）

| 位置 | 旧断言 | 新断言 | 豁免依据 |
| --- | --- | --- | --- |
| ApiConfigGuiTests 主表列数（约 :872） | `columnCount() == 12` | `columnCount() == 13`，并新增 `item(0,12).text() == "hnwb"` | 用户双平台要求第 3 条「每条任务记录平台来源」：主表追加第 13 列「平台来源」。前 12 列列序与全部内容断言原样保留，另在代码内注明豁免。 |

## 二、tests/test_real_api_tp001r1.py（8 类调整）

### 1. 列表桩数据 make_task_record：移除 message、send_time→push_start_at、补 type=1
- 旧：列表记录含 `"message": "R1 演示消息内容（虚构）"` 与臆造键 `send_time`。
- 新：列表**不含 message**；发送时间键为 `push_start_at`；`type=1`（群任务）。
- 依据：R2 §二「禁止继续从 /wxb-task/list 假设存在 message 字段」、§八「不允许在列表 Stub 中人为添加 OpenAPI 没有的 message 字段」、§五.1「正确使用 push_start_at」、§三 type 枚举。旧桩形态本身违反任务书，属必须修正项。

### 2. make_adapter 构造签名适配
- 新增注入 `repo=self.repo`（群映射/职位快照依赖）与 `detail_interval=0`（测试免请求间隔等待）。
- 依据：R2 §二.9 限制请求频率的实现参数；非断言放宽。

### 3. 新增 seed_task_details 辅助（各既有用例补调用）
- 为列表任务注册详情与职位桩，消息经「详情 messages→职位 ID→/job/info→模板」链路真实生成。
- 涉及用例：列表解析、分页聚合、NULL wxid、非 dict 项、增量不宣称、同步统计、wxid 拒绝、去重、未知状态等。
- 依据：R2 §二.2~5 逐条详情组合链路。旧桩无详情→新链路按设计记 detail_error 拒收，属桩数据补齐，断言强度不降。

### 4. test_list_parse_and_field_mapping：未映射群不进 group_name
- 旧：`group_name == "wrR1ChatA"`（取 to_wxids 首个标识）。
- 新：`group_name == ""`；`to_wxids_list` 完整保留两标识；`force_paused_reason` 含「未映射」；message 含职位链路生成的「演示职位2286」。
- 依据：R2 §三.5「未映射的群必须进入明确的待处理状态，不能自动关联」、§三「外部群标识与本机企微群名称绝不能自动认为相同」。旧断言把外部标识当群名，正是 R2 要修复的缺陷。

### 5. test_sync_now_real_inserts_and_stats：双群未映射 → paused 待处理
- 旧：`row["status"] == "pending"`。
- 新：`status == "paused"` 且 `result["inserted_paused"] == 1`。
- 依据：R2 §三.5/§三.6 多群与未映射策略；任务仍入库（不静默丢弃），但不可调度，等待人工映射。

### 6. test_missing_group_or_message_format_error → test_missing_group_or_message_pending_paused（重写）
- 旧：缺群名/缺消息 → `inserted == 0`、`skipped_format == 2`（整条拒收）。
- 新：`inserted == 2`、`inserted_paused == 2`、`skipped_format == 0`；逐条 `status == "paused"` 且 `sync_error` 非空。
- 依据：R2 §二.6「不能静默跳过」与 §三.5 待处理语义：缺群/缺消息的任务必须入库留痕并安全暂停，而非拒收消失。终态（completed/cancelled 等）不被强制暂停覆盖；非 pending 终态允许空群名/空消息入库。安全约束（paused 不可调度、wxid 精确匹配）全部保留。

### 7. test_null_wxid_kept_none：详情不回填列表 NULL wxid
- 断言不变（`wxid is None`），补充注释明确「详情不得把列表 NULL wxid 回填成可执行值」。
- 依据：R2 §七.4~6 单节点规则；实现侧已删除详情回填逻辑（保守处理），测试语义与旧版一致。

### 8. 外部群映射用例：group_name 空 + 原始标识保留于快照
- 旧：`group_name == "wrR1ChatA"`（原样保留外部标识于群名字段）。
- 新：`group_name == ""`、`status == "paused"`，外部标识保留在 `meta["raw_json"]` 供人工映射。
- 依据：同第 4 项；信息不丢失，只是不再冒充本机群名。

## 三、未调整项（明确保留）

- 模拟平台 57 项专项（test_mock_platform_api.py）：**零改动**，全部通过。
- 单节点 wxid 拒绝、去重、分页、故障注入、发送安全（TP-015 遗留）等既有断言：**零放宽**。
- test_gui.py「模拟同步」弹框断言：通过 multi 结果仅含 hnwb 时拆包回落旧单平台路径保持兼容，**未改测试**。
- test_ui_framework.py 窗口标题版本断言（0.1.8）：版本号 0.1.8-R2 仍含 0.1.8 前缀，**未改测试**。

## 四、验证结果

- R1 套件调整后：84 项全部通过（Temp\tp_r2_r1_after.log、Temp\tp_r2_r1_recheck.log）。
- R2 新增专项 tests/test_real_api_tp001r2.py：92 项全部通过（Temp\tp_r2_tests.log）。
- 全量回归：见 docs/测试报告_TP-API-001-R2.md 所附原始日志。

> 本记录随 R2 提交入库，供独立审核逐项核对。