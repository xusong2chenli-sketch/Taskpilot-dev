# 测试报告（TP-API-001-R1 / 0.1.8-R1）

日期：2026-12-22 ｜ 分支：feature/TP-API-001-mock-platform-api ｜ 环境：Windows 11，Python 3.14.6，PySide6 6.12.1

## 1. 执行汇总（真实运行数字）

| 轮次 | 命令 | 结果 |
|---|---|---|
| 语法编译 | `python -m compileall -q taskpilot tests main.py` | 通过 |
| A 类·模拟专项 | `python -X utf8 -m unittest tests.test_mock_platform_api -v`（offscreen＋NO_PROXY） | **Ran 57 tests OK**（无退化） |
| B/C 类·R1 专项首跑 | `python -X utf8 -m unittest tests.test_real_api_tp001r1 -v` | 84 项：82 过＋1 ERROR＋1 FAIL（见 §4） |
| B/C 类·修复后复跑 | 同上 | **Ran 84 tests in 41.517s OK** |
| B/C 类·日志留存复跑 | 同上（输出重定向） | **Ran 84 tests in 41.707s OK** |
| D 类·全量回归 | `python -X utf8 -m unittest discover -s tests -v`（offscreen＋NO_PROXY） | **Ran 478 tests in 132.471s OK**（EXIT=0） |

全量 478 ＝ 337 既有基线 ＋ 57 模拟专项 ＋ 84 R1 专项。模块分布：core 27 / reliability 37 / stability 17 / gui 20 / node_rule 44 / send_safety 54 / api_sync 74 / ui_framework 30 / ui_integration 34 / mock_platform 57 / real_api_tp001r1 84。

原始日志（随 ZIP 交付，.gitignore 排除 *.log 不入 Git）：
- `docs/test_logs/full_regression_0.1.8-R1.log`（478 项逐条全文）
- `docs/test_logs/new_tests_0.1.8-R1.log`（84 项逐条全文）

## 2. 测试环境关键处置（如实记录）

**系统代理截获环回问题：** 本机注册表 ProxyEnable=1（127.0.0.1:33210，ProxyOverride=<local>），urllib 经 getproxies_registry 读代理，导致"桩服务停机→应得 NETWORK"用例实际收到代理返回的 HTTP 502→SERVER，首跑假失败。诊断：最小复现确认停机后 urlopen 得 502 Bad Gateway 而非 ConnectionRefused；环境变量无代理但注册表有。**处置：所有本地测试命令加 `NO_PROXY="127.0.0.1,localhost" no_proxy="127.0.0.1,localhost"` 环回直连；未修改系统设置、未修改产品源码。** R1 专项测试基类 setUp 内亦设置该环境变量（双保险）。

UI 测试统一 `QT_QPA_PLATFORM=offscreen`；截图冒烟用 `QT_QPA_PLATFORM=windows`（真实窗口渲染）。

## 3. R1 专项覆盖（tests/test_real_api_tp001r1.py，84 项，本地桩）

桩服务：ThreadingHTTPServer 127.0.0.1 随机端口，仅 GET（非 GET 一律 405），X-Api-Key 校验（虚构 TEST_KEY），故障注入 401/403/429/500/90002/未知业务码 77777/坏 JSON/非 dict/挂起超时。**全部测试数据虚构脱敏，无真实密钥与个人信息。**

| 测试类 | 覆盖（任务书 §八 B/C 对照） |
|---|---|
| RequestAuthTests | Key 进头不进 URL；错 Key 401→AUTH；90002→AUTH；适配器空 Key 拒绝且零请求；job_info 空 ID 拒绝；全程仅 GET；health_check 成功/鉴权失败 |
| ErrorMatrixTests | 403→AUTH；429→SERVER 含"429"；500→SERVER；未知业务码→SERVER 保守；坏 JSON→FORMAT；非 dict→FORMAT；挂起→NETWORK 超时；停机→NETWORK；错误文案不含 Key；detail 空 ID 零请求；40401→SERVER |
| TaskListMappingTests | 字段映射（含 created_at/updated_at 键名约定）；raw 保留；to_wxids[0] 线索；send_time 时区→naive；分页 offset 聚合；空列表；wxid None 保留；坏记录不丢批；supports_incremental=False 游标 None；extract_list_payload 保守提取；simulated=False |
| SyncEngineRealTests | 真实源同步入库统计；wxid 不匹配拒绝；空/NULL/空格拒绝；重复去重；未知状态→paused＋sync_error；completed/cancelled 映射；**raw 脱敏（嵌套凭据剔除）**；缺群名/消息格式跳过；网络失败保留已有任务 |
| GroupEndpointsTests | 群列表/标签解析；缓存持久化跨实例；坏结构 ok=False 不写缓存；**拉取不自动生成映射**；set/覆盖记旧值/remove 校验；to_wxids 同步后 group_name 原样保留且 resolve unmapped |
| SecurityStoreTests | DPAPI 往返（win32 密文≠原文）；空串；损坏密文→("",False) 不返密文；明文透传 |
| ApiConfigModeTests | 未配置切 real 拒绝；非法 mode 拒绝；落盘 raw 不含 Key＋get_config 解密回填；key_encrypted=True；篡改密文→key_decrypt_failed＋空 Key；探测成功→connected_verified；90002 失败不升级；未配置探测零请求；legacy test_connection 语义保留 |
| JobIdParseTests | 顶层 job_ids/extra_job_ids；messages JSON 字符串嵌套；数组去重保序；非法 JSON 明确错误；无关 id 键不猜；类型非法；顶层优先 |
| JobDetailUrlTests | /job/{id} 生成；非法 ID（../etc 等）拒绝；小程序路径 verified=False＋note；模板缺占位符拒绝 |
| JobMessageTests | 单职位 ok＋simulated=False＋含名称薪资 URL；多职位全含＋分隔线＋detail_urls；缺 ID message 空；职位不存在错误；接口 500 错误；部分失败整体拒绝但 jobs 保留；缺字段"（未提供）"＋missing_fields；消息与 ID 顺序对应；messages 端到端；模拟源双层标注；map_job_info raw 剔凭据 |
| TemplateConfigTests | 默认模板；configure 持久化跨实例生效；未知占位符拒绝且不改存；空模板拒绝；build_single 缺 ID/None 抛错；build_for_task 空列表拒绝；{job_id} 占位符 |

## 4. 首跑两处失败与修复（修实现/修测试笔误，不放宽断言）

1. **ERROR test_list_parse_and_field_mapping**：测试断言用了 `rec["external_created_at"]`，但 ExternalTask.to_record()（models.py:44-57）约定输出键名为 `created_at/updated_at`。**属测试笔误**，断言改为正确键名（并加注释说明约定），非放宽。
2. **FAIL test_raw_redacted_no_credentials**：落库 raw_json 含 `"token": "SHOULD-NOT-STORE-T"`。**属源码真实缺陷**：sync_service._redacted_raw 只过滤顶层凭据键，RealApiAdapter._map_record 的嵌套 record["raw"] 内凭据未脱敏。修复：_redacted_raw 对 cleaned["raw"]（dict）同样按 sensitive 集合过滤一层（最小改动；模拟记录无 raw 键不受影响）。修复后 84 项全过＋478 项全量回归确认无副作用。

## 5. 旧测试零退化与书面豁免

- 旧 394 项（337 基线＋57 模拟专项）**零删除/零跳过/零放宽**；仅 3 处断言按 R1 任务书 §二/§六 书面豁免改写（test_default_mode_mock_and_real_rejected / test_real_adapter_placeholder_rejects / test_mode_combo_and_banner，详见《已知问题与下一步建议》§四）。
- legacy test_connection"尚未配置真实接口"语义原样保留；mock 态 UI 文案关键词全部保留；窗口标题"0.1.8"子串断言对"0.1.8-R1"仍成立。

## 6. 真实性边界（必须如实声明）

- **B/C 类全部为本地桩测试**，验证适配器/服务层对任务书所述响应形状的处理逻辑；**不是真实 hnwb.net 平台验证**。
- 真实平台带 Key 调用、messages 真实脱敏样例、/job/info 真实字段、分页真实语义、/pages/jobs/detail 小程序访问方式：**均未完成**（阻塞于用户提供 OpenAPI JSON＋只读 Key），已在各文档明确标注，未用桩结果冒充。
- 公开无 Key 探测（90002 网关/首页重定向//job/2286 可开）为真实证据，已记录于链接验证报告。

## 7. Windows 界面冒烟与截图

见《冒烟日志_TP-API-001-R1.md》与 docs/ui_screenshots_0.1.8-R1/（真实窗口渲染，临时演示库＋虚构数据，Key 掩码显示）。