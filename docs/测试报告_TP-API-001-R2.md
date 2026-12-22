# 测试报告（TP-API-001-R2 · 0.1.8-R2）

日期：2026-12-22 ｜ 分支：feature/TP-API-001-mock-platform-api ｜ 运行环境：Windows 11 ＋ Python 3.14.6 ＋ PySide6（offscreen）

## 一、结果总览（以实际运行为准）

| 套件 | 用例数 | 结果 | 原始日志 |
| --- | --- | --- | --- |
| R2 新增专项 tests/test_real_api_tp001r2.py | 92 | 全部通过（OK，约51s） | docs/test_logs/new_tests_0.1.8-R2.log |
| R1 专项复跑 tests/test_real_api_tp001r1.py（R2 语义调整后） | 84 | 全部通过（OK，约41s） | docs/test_logs/r1_recheck_0.1.8-R2.log |
| 全量回归（unittest discover，全部套件） | 570 | 全部通过（OK，约180s） | docs/test_logs/full_regression_0.1.8-R2.log |
| Windows 实际运行截图（10 张） | — | SMOKE_OK，FAILED=[] | docs/test_logs/screenshots_0.1.8-R2.log |

570 ＝ 既有 478（337 基线＋57 模拟专项＋84 R1 专项）＋ R2 新增 92。零失败、零错误、零跳过异常。

## 二、R2 新增专项覆盖（对应任务书 §八 16 类）

| §八条目 | 覆盖位置（test_real_api_tp001r2.py） |
| --- | --- |
| 1 列表不含 message | HnwbChainTests：列表桩严格无 message，消息仅由详情职位链路生成 |
| 2 每条任务自动请求详情 | HnwbChainTests：逐条 detail 请求计数断言 |
| 3 messages 真实脱敏样例解析 | HnwbChainTests：{"type":"job_card","content":{"job_id":…}} 样例 |
| 4 详情超时/404/鉴权失败 | HnwbChainTests：stub 缺详情→40401；patch 注入 NETWORK/AUTH |
| 5 单条详情失败不垮批 | HnwbChainTests：失败记 ID＋原因，其余正常入库 |
| 6 type=1/2 区分 | HnwbChainTests：type=2 unsupported 不请求详情 |
| 7 多群 to_wxids 解析 | parse_to_wxids 逗号/去重/保序；多群策略断言 |
| 8 群映射成功/未映射/多群 | HnwbChainTests＋DualPlatformTests（两平台映射隔离） |
| 9 数字状态 1~7 映射 | map_real_status 全表＋99 未知＋空＋字符串"3"；status=3 入库 paused 含「推送中」 |
| 10 push_start_at 时间处理 | 时区转换断言；delayed_time 仅透传不调度 |
| 11 职位 ID 提取与多职位消息 | HnwbChainTests＋SxjobListMappingTests（真实短链进消息） |
| 12 职位接口失败/字段缺失 | force_paused「职位消息生成失败」；缺字段「（未提供）」 |
| 13 递归敏感字段脱敏 | RedactionTests：嵌套 dict/list/tuple/大小写/入参不变/引擎快照 |
| 14 模拟 HTTP API 回归 | 既有 test_mock_platform_api 57 项零改动全过（全量回归内） |
| 15 单节点 wxid 规则回归 | 既有套件＋R2 SxjobSyncEngineTests（未配置节点拒绝） |
| 16 发送安全回归 | 既有 TP-015 相关套件零改动全过（全量回归内） |

另覆盖用户 8 条双平台要求：独立配置键（api_config / api_config_sxjob）、独立连接测试、平台来源记录、同 ID 跨平台不判重（"100" vs "sxjob:100"）、分别适配统一格式、单节点规则保留、群映射隔离（external_group_mapping / external_group_mapping_sxjob）、SyncWorker 双向故障隔离（一个平台异常不影响另一平台）。

安全专项：DPAPI fail closed（加密不可用→整体拒绝保存、无半写、不明文回退）；旧明文兼容读取＋再保存升级加密；测试全程仅用虚构 Key（tp-r1-demo-key-001 / tp-r2-sxjob-demo-key-001），真实凭据未进入任何测试、日志与仓库。

## 三、旧测试调整

仅 2 个文件最小调整，逐项书面豁免见 docs/旧测试调整豁免记录_TP-API-001-R2.md。未删除任何用例、未放宽任何安全断言；模拟平台 57 项专项零改动。

## 四、真实验证与模拟测试的边界（如实区分）

- **已真实验证（第一阶段只读取证）**：sxjob.net GET /openapi/job/list 真实可达、成功码 200、分页 limit/offset 与 order=-id 真实生效（total=1143）、无权访问返回 HTTP 422＋code=90006；证据见 docs/evidence_TP-API-001-R2/ 与 docs/sxjob_api_probe_report.md。
- **桩测试（非真实验证）**：本报告全部自动化测试使用本地 HTTP 桩，形态严格按取证报文构造；桩通过≠真实平台联调通过。
- **待验证（资料缺失）**：hnwb.net 真实 Key 未提供（等用户本机配置 TASKPILOT_HNWB_API_KEY），hnwb 任务列表/详情/messages/职位/群接口的真实联调仍标记「待验证」；/pages/jobs/detail 小程序路径未验证，不作可用链接。
- **假设声明**：sxjob 职位无节点归属字段，导入归属本机已配置节点 wxid（未配置则引擎拒绝）；sxjob 无目标群与计划时间，导入为 paused 待人工配置。

## 五、结论

R2 专项 92 项、R1 复跑 84 项、全量 570 项全部通过；截图冒烟 SMOKE_OK。交付后等待独立代码审核，不自行宣布正式验收通过。