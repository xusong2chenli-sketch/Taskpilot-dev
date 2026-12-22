# 交付报告（TP-API-001-R1 / 0.1.8-R1）

日期：2026-12-22 ｜ 任务性质：0.1.8 补充整改（保留模拟 API，增量开发，未推倒重写）

## 一、版本与 Git 信息

| 项目 | 值 |
|---|---|
| 目标版本 | 0.1.8-R1（APP_VERSION，config.py） |
| 分支 | feature/TP-API-001-mock-platform-api（原分支增量，未合并 main/develop，未打 Tag，未 force push） |
| 基线 HEAD | ba0a312760fb302f0a3dd490d376f15fceb27030（TP-API-001 收口） |
| 本轮提交 | 六模块提交见 §七（ea97cf7 / 849449d / 094a390 / a5dc59a / 3c6dcbab / 6b08c29，完整 ID 见 §七） |
| 最终 HEAD | 以远程分支最新提交为准（含提交号回填与打包复验补记提交） |
| 数据库 | SCHEMA_VERSION=6，**零迁移**（加密 Key/群映射缓存/职位模板均存既有 app_settings JSON 键） |
| 交付包 | TaskPilot_开发测试版_0.1.8-R1.zip（195 文件，5,955,969 字节；SHA256 见 §七） |

## 二、验收标准逐条状态（任务书 §九，14 条）

| # | 验收项 | 状态 | 依据与说明 |
|---|---|---|---|
| 1 | 模拟 HTTP API 保持可用 | ✅ 完成 | mock_platform/ 零改动；A 类模拟专项 57 项全过（真实 HTTP，无退化） |
| 2 | 真实任务列表接口完成适配 | ✅ 代码完成（本地桩验证） | HnwbReadonlyClient.task_list＋RealApiAdapter 分页聚合/字段映射；**真实平台带 Key 调用未执行（待 OpenAPI JSON＋Key）** |
| 3 | 真实任务详情接口完成适配 | ✅ 代码完成（本地桩验证） | task_detail(id)；messages/remark/job_ids/extra_job_ids/statistics 解析链路；真实验证同上待资料 |
| 4 | messages 结构有实际脱敏样例依据 | ❌ 未完成 | **真实脱敏样例待用户提供只读 Key 后取证**；当前解析规则基于任务书描述＋本地桩构造样例，已在文档中如实标注，未冒充真实样例 |
| 5 | 职位 ID 解析规则有证据 | ⚠️ 部分完成 | 解析规则已实现并桩测（只认明确命名键 job_id/job_ids/extra_job_ids，messages JSON 字符串递归，非法明确报错不猜测）；**真实报文证据待 Key** |
| 6 | /job/info 完成适配 | ✅ 代码完成（本地桩验证） | job_info(id)＋字段映射表（以任务书 OpenAPI 描述为据）；真实字段核对待 Key |
| 7 | /pages/jobs/detail 页面链接参数经过验证 | ⚠️ 部分完成 | 公开无 Key 实测：该路径重定向回首页（非普通网页，疑小程序路径），verified=False 如实标注；网页格式 /job/{id}（样例 /job/2286）浏览器可开已验证；**小程序环境访问方式/参数未验证，不假装普通链接验证成功** |
| 8 | 职位消息能够正确生成 | ✅ 完成（桩数据验证） | JobMessageBuilder 模板可配置；单/多职位/缺 ID/接口失败/缺字段/ID 对应 84 项中的 C 类全过；缺字段"（未提供）"不虚构 |
| 9 | 外部群映射不发生错误自动关联 | ✅ 完成 | chat_id→本机群名仅人工确认映射；resolve_chat_id 无映射返回 unmapped 绝不自动等同；截图 04 验证 wrR1ChatB 未映射不关联 |
| 10 | 单节点 wxid 规则无回归 | ✅ 完成 | node_rule 44 项＋send_safety 54 项全过；空/NULL/不匹配拒绝逻辑零改动 |
| 11 | 真实 API 与模拟 API 清晰区分 | ✅ 完成 | 双适配器分离→统一 ExternalTask；simulated 标注贯穿；UI 模式文案切换＋"[真实只读同步]"＋模拟横幅保留；对照表文档 |
| 12 | 全量测试通过 | ✅ 完成 | **478 项 OK（132.471s，EXIT=0）**＝337 基线＋57 模拟＋84 R1；原始日志 docs/test_logs/（随 ZIP） |
| 13 | 源码能够独立启动 | ✅ 完成 | windows 冒烟 SMOKE_OK（16 张截图，临时演示库虚构数据）；compileall 通过 |
| 14 | 提交完整交付包和测试资料 | ✅ 完成 | ZIP＋双原始日志＋16 张截图＋11 份文档（校验值待回填） |

**结论：14 条中 10 条完成、2 条部分完成（#5/#7）、1 条未完成（#4）、#2/#3/#6 代码完成但真实平台验证待资料。未达"全部完成"验收门槛，不申请正式验收；阻塞项唯一：用户提供 hnwb.net OpenAPI JSON＋只读 API Key。**

## 三、测试记录（真实执行，非估算）

- A 类模拟专项：**57 项 OK**（NO_PROXY 环回直连＋offscreen，无退化）。
- B/C 类 R1 专项：**84 项 OK（41.517s）**，tests/test_real_api_tp001r1.py，11 类（鉴权头/错误矩阵/列表映射/同步引擎/群与标签/DPAPI/模式门控/职位 ID 解析/链接/消息/模板），本地桩 ThreadingHTTPServer 仅 GET，故障注入 9 种，虚构脱敏数据（TEST_KEY 为演示键，非真实密钥）。
- D 类全量回归：**478 项 OK（132.471s，EXIT=0）**。原始日志：docs/test_logs/full_regression_0.1.8-R1.log（478 全文）、new_tests_0.1.8-R1.log（84 全文）。
- 首跑 82 过 2 败如实记录：①测试键名笔误（to_record 输出 created_at/updated_at）修正；②**源码真实缺陷**——_redacted_raw 不清嵌套 raw 凭据（Key 可随快照落库）→修实现后全过，未放宽测试。
- 环境处置：系统代理截获环回 HTTP 致故障注入假失败→测试命令加 NO_PROXY 环回直连（未改系统设置/产品源码）。
- 旧测试零删除/零跳过/零放宽；**3 处书面豁免**（test_mock_platform_api：real 模式启用/空 Key 防护/选项启用，依据 R1 任务书 §二/§六，详见已知问题清单 §四）。
- windows 冒烟：SMOKE_OK，16 张截图（docs/ui_screenshots_0.1.8-R1/），抽查 3 张确认 Key 掩码/映射零自动关联/预览按钮正确。

## 四、安全与发送约束落实

- 真实平台本阶段**只读**：客户端仅 GET，无创建/修改/删除/回填/发送调用。
- API Key：X-Api-Key 请求头，不进 URL/日志/异常/截图/报告/源码/Git；**DPAPI 加密存储已实现**（当前用户范围；失败回退明文＋key_encrypted=False 明示风险；解密失败空 Key＋标记，不返密文）。
- 单节点 wxid 精确匹配零回退；真实企微发送仍禁用；模拟成功不显示为真实发送；TP-015 发送安全保留，**不宣称 exactly-once**。
- 外部状态保守映射（未知→paused 不执行）；真实增量语义未验证，supports_incremental=False 不宣称。

## 五、未完成项清单（明确标记，禁止冒充）

1. **真实平台带 Key 只读调用未执行**（阻塞：OpenAPI JSON＋只读 Key 待用户提供）——验收 #4 未完成、#5/#7 部分完成、#2/#3/#6 真实验证待补。
2. messages 真实脱敏样例未取证；/job/info 真实字段未核对；分页 limit/offset/order 真实语义未验证。
3. /pages/jobs/detail 小程序访问方式/参数/登录态未验证（verified=False）。
4. 真实企微发送禁用（后续发送安全验收）；exactly-once 未实现。
5. DPAPI 不可用环境明文回退风险（已明示）；旧明文 Key 迁移清理待真实 Key 到位后执行。
6. GUI 人工桌面交互未验收（offscreen＋windows 冒烟通过）；长时间运行稳定性未验证。
7. 增量-only 删除盲区保留（外部软删除不自动取消本地任务，保守保留）。

## 六、交付资料清单

- TaskPilot_开发测试版_0.1.8-R1.zip（源码＋docs 全部 md＋原始日志＋截图；排除 __pycache__/.db；日志与截图不入 Git 随 ZIP 单独加入）
- docs/OpenAPI接口映射_TP-API-001-R1.md
- docs/职位ID解析与messages结构说明_TP-API-001-R1.md（真实样例标未完成）
- docs/job_info字段映射表_TP-API-001-R1.md
- docs/职位详情页面链接验证报告_TP-API-001-R1.md（六项逐条＋公开探测证据）
- docs/职位消息生成示例_TP-API-001-R1.md（桩数据声明）
- docs/模拟与真实功能对照表_TP-API-001-R1.md
- docs/已知问题与下一步建议_TP-API-001-R1.md（3 处豁免＋缺陷修复记录）
- docs/测试报告_TP-API-001-R1.md
- docs/冒烟日志_TP-API-001-R1.md
- docs/文件修改清单_TP-API-001-R1.md
- docs/test_logs/full_regression_0.1.8-R1.log＋new_tests_0.1.8-R1.log
- docs/ui_screenshots_0.1.8-R1/（16 张 PNG）
- README.md / CHANGELOG.md / TASKPILOT_PROJECT_STATE.md（升 0.1.8-R1）

## 七、提交记录（待回填）

| 模块 | 提交说明 | Commit ID |
|---|---|---|
| feat(security) | DPAPI 密钥加密存储＋real 模式门控＋只读连接测试 | ea97cf71952f5fa1e6a4240a41d03c887d898a30 |
| feat(api) | 真实只读适配器五接口＋错误矩阵＋嵌套 raw 脱敏修复 | 849449d6433ae8ba1904b22f8802ade0cc45275e |
| feat(job) | 职位标准对象/解析/链接/消息模板＋外部群映射服务 | 094a3900038e2e4c2a87a836a32259420fa65650 |
| feat(ui) | R1 UI 增量＋版本 0.1.8-R1 | a5dc59a062c85644c50863ec92ad7462517425e2 |
| test(api) | R1 专项 84 项＋3 处书面豁免 | 3c6dcbab02580016b418a4b3565d6e7cc3b8ae89 |
| docs(api) | R1 交付文档＋README/CHANGELOG/STATE 升 0.1.8-R1 | 6b08c29bf9c08009fc379ed68a31ccaf68a24c30 |

ZIP SHA256：`75b1bf56d8ab20e136661e2bcba27494c099461a2b2a3e265e1aaeac93e2854e`（195 文件，5,955,969 字节；含双原始日志＋16 张 R1 截图；排除 __pycache__/.db）

解压独立复验（临时目录，2026-12-22）：
- compileall（taskpilot/tests/main.py）通过；
- R1 专项 84 项复跑 **OK（41.437s，EXIT=0）**；
- windows 独立启动冒烟 **SMOKE_OK**（标题"TaskPilot - 开发测试版 0.1.8-R1"，临时演示库，安全关闭 EXIT=0）。

推送记录：ba0a312..07b6675 → origin/feature/TP-API-001-mock-platform-api（经本机系统代理＋openssl 证书后端；原 6528 代理端口已关闭、schannel 经代理握手挂起，如实记录处置过程，未改系统设置）。