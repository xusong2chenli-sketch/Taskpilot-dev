# 已知问题与下一步建议（TP-API-001-R1 / 0.1.8-R1）

日期：2026-12-22

## 一、阻塞项（等待用户资料，未完成如实标记）

| # | 事项 | 影响 | 需要用户提供 |
|---|---|---|---|
| 1 | OpenAPI JSON 未到位 | 接口参数/字段/分页语义无法核对；验收 §九.4/5/7 无法闭环 | 完整 hnwb.net OpenAPI JSON 文件 |
| 2 | 只读 API Key 未到位 | 无法真实调用五个接口取证；messages 真实脱敏样例缺失 | 只读 Key（放 D:\TaskPilot 下文本文件，不进源码/日志/Git） |
| 3 | /pages/jobs/detail 小程序环境 | 页面参数名/登录态未验证，verified=False | 平台方说明或小程序实测环境 |

**禁止用模拟/桩测试结果冒充真实 API 验证**——本轮所有真实适配测试均为本地桩（127.0.0.1），已在文档与测试报告中明确标注。

## 二、本轮修复的真实缺陷

1. **嵌套 raw 凭据脱敏缺口（已修复）**：sync_service._redacted_raw 原只清顶层凭据键；RealApiAdapter 把原始报文放 record["raw"] 嵌套 dict，其中 api_key/token 会随快照落库。修复：对 cleaned["raw"]（dict）同样按 sensitive 集合过滤。专项 test_raw_redacted_no_credentials 验证落库 raw_json 不含凭据。模拟记录无 raw 键，不受影响。

## 三、保留的既有限制（未解决，不宣称已解决）

1. **真实企微发送禁用**：TP-015 发送安全问题保留；端到端 exactly-once 未实现（幂等基础/租约/心跳/fencing/核验守卫已在，物理确认缺失）。
2. **DPAPI 回退明文风险**：非 Windows 或 DPAPI 调用失败时回退明文存储，key_encrypted=False＋UI 明示风险；掩码≠加密。
3. **增量删除盲区**：外部软删除不自动取消本地已导入任务（真实删除语义待文档，保守保留）。
4. **真实增量未宣称**：RealApiAdapter supports_incremental=False，游标不推进；真实增量语义待 OpenAPI 验证后再启用。
5. **未知业务码保守归 SERVER**：除 90002（AUTH）外非 0 业务码不猜测语义，统一服务端错误处理；真实码表到位后细化。
6. **/job/{id} 可达性仅抽样验证**：首页实测样例可开；不存在/下架职位行为未验证。

## 四、旧测试书面豁免记录（共 3 处，均依据 R1 任务书 §二/§六）

| 测试 | 原断言 | 新断言 | 依据 |
|---|---|---|---|
| test_mock_platform_api.test_default_mode_mock_and_real_rejected | set_api_mode("real") 一律 ValueError | 未配置（缺 url/key）仍 ValueError；配置齐备后 real→real_configured＋清游标；可回 mock | R1 要求启用真实只读模式 |
| test_mock_platform_api.test_real_adapter_placeholder_rejects | 空构造 fetch_tasks 抛 NotImplementedError | 空 Key 抛 SyncError FORMAT"API Key 未配置"且零网络请求 | 占位实现改为真实适配器，空 Key 防护 |
| test_mock_platform_api.test_mode_combo_and_banner | real_item.isEnabled()==False | ==True；mock 横幅断言原样保留 | 真实模式 UI 启用 |

其余旧测试**零删除/零跳过/零放宽**：legacy test_connection"尚未配置真实接口"语义原样保留（真实探测走新方法 test_real_connection）；窗口标题断言"0.1.8"子串对"0.1.8-R1"仍成立；mock 态全部文案关键词保留。

## 五、环境事实（影响测试执行，非产品缺陷）

- 本机系统代理（注册表 ProxyEnable=1，127.0.0.1:33210）会截获环回 HTTP 返回 502，导致"服务停机→NETWORK"类故障注入假失败。**处置：测试命令加 NO_PROXY/no_proxy=127.0.0.1,localhost 环回直连；未改系统设置、未改产品源码。** 复现与诊断记录见测试报告。
- Python 3.14.6＋PySide6 6.12.1；HTTP 全用标准库 urllib（环境无 requests/httpx）。

## 六、下一步建议（按优先级）

1. 用户提供 OpenAPI JSON＋只读 Key → 执行任务 #4 真实只读取证（messages 样例/分页/job 字段/页面参数），修订映射文档并去掉"待验证"。
2. 真实取证后评估启用增量同步与未知业务码细化。
3. 发送安全专项验收（TP-015 后续）→ 才允许真实企微发送。
4. 小程序页面路径取证 → 更新 JobDetailUrlBuilder verified 标记。
5. 审核通过后按流程合并（本轮不合并 main/develop、不打 Tag）。