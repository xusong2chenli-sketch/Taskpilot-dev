# 测试报告——TP-API-001（0.1.8）外部平台模拟 API 系统与真实接口适配架构

日期：2026-12-22｜执行环境：Windows 10（19045）+ Python 3.14.6 + PySide6_Essentials 6.12.1｜分支：feature/TP-API-001-mock-platform-api（基线 b250bcf28ac5cc3345300d0b0a16fd178fece5be）

**结果标注分类**：①实际运行通过 ②自动化测试通过 ③模拟环境验证 ④未验证 ⑤尚未实现。本报告所有"通过"均为真实执行结果，原始命令与输出全文见 docs/测试日志_TP-API-001.md（394 项逐条）、docs/新增测试日志_TP-API-001.md（57 项逐条）、docs/冒烟日志_TP-API-001.md；原始 .log 三件随 ZIP 交付（.gitignore 排除 *.log）。

## 一、执行命令与结果（真实执行）

| 命令（cwd=仓库根） | 结果 |
|---|---|
| `python -m compileall -q taskpilot tests mock_platform main.py` | 通过（无输出，退出码 0） |
| `QT_QPA_PLATFORM=offscreen python -X utf8 -m unittest tests.test_mock_platform_api -v` | **Ran 57 tests in 61.201s — OK**（0 失败/0 错误/0 跳过） |
| `QT_QPA_PLATFORM=offscreen python -X utf8 -m unittest discover -s tests -v` | **Ran 394 tests in 148.538s — OK**（0 失败/0 错误/0 跳过） |
| `QT_QPA_PLATFORM=windows PYTHONPATH=仓库根 python -X utf8 tp_api001_shots.py docs/ui_screenshots_0.1.8` | **SMOKE_OK pages=13**（真实 HTTP 手动同步 21 条入库/外部暂停同步/故障 500 提示/最大化/还原/缩放 1280→1060/安全关闭） |

全量 394 = 旧基线 337（core27/reliability37/stability17/gui20/node_rule44/send_safety54/api_sync74/ui_framework30/ui_integration_tp002_34）+ 本轮新增 57。

## 二、新增专项 57 项分类（tests/test_mock_platform_api.py，全部真实 HTTP）

每用例独立启动 MockPlatformServer（随机端口、内存库）+ 临时业务库 + 节点 wxid_demo_node；TaskPilot 经 urllib 真实 HTTP 请求通信，**不直接读取模拟服务内部数据**。

| 测试类 | 项数 | 覆盖 |
|---|---|---|
| ServerStartupAuthTests | 6 | 服务启动/健康检查/Key 正确/Key 错误 401/缺 Key 401/错误响应结构 |
| PaginationTests | 2 | 分页参数与三页聚合/非法分页参数 400 |
| IncrementalSyncTests | 5 | updated_since 严格大于与非法值 400/游标推进持久化+二次增量/整批拉取失败（500）保留旧游标/新建任务增量可见/游标持久化配置 |
| TaskCrudHttpTests | 6 | HTTP 新增 201/重复 409/修改 PUT/详情/404/软删除 |
| NodeRuleAndFieldTests | 4 | wxid 精确匹配/不匹配拒绝/空与 NULL 拒绝/缺字段与非法时间单条拒绝不丢批 |
| DedupAndChangeTests | 7 | 重复去重/多次同步一致性/内容变更 updated 计数/sending 保护不更新/终态保护/wxid 变更不更新归属置 paused/仅时间戳推进不更新 |
| FaultInjectionTests | 13 | 401/403/404/429/500/503/网络超时/服务不可达/坏 JSON/必填字段缺失/分页不完整/增量重复返回/故障次数限定复位 |
| ApiModeAndConnectionTests | 8 | 默认 mock 模式/real 拒绝/RealApiAdapter 占位 NotImplementedError/test_mock_connection 可达/未配置/错 Key/文案不含 Key 且无"连接成功"/旧 test_connection 不伪造成功 |
| UiHttpSyncTests | 6 | 模式下拉与常驻横幅/主窗口自动装配 HTTP 适配器/UI 手动同步经 HTTP 入库/定时器自动同步/同步错误提示与恢复/测试连接按钮走真实 HTTP |

## 三、任务书 §12 十八项测试对照（全部①实际运行通过/③模拟环境验证）

| # | 要求 | 证据 |
|---|---|---|
| 1 | 模拟 HTTP 服务启动 | ServerStartupAuthTests（真实端口监听+GET /health 200） |
| 2 | API Key 正确/错误 | ServerStartupAuthTests + ApiModeAndConnectionTests（200/401） |
| 3 | 分页 | PaginationTests（26 条 3 页聚合） |
| 4 | 增量同步 | IncrementalSyncTests（严格大于/游标持久化/整批失败保留旧游标） |
| 5 | 任务新增 | TaskCrudHttpTests（POST 201→增量同步入库） |
| 6 | 任务修改 | TaskCrudHttpTests + DedupAndChangeTests（PUT→updated 计数） |
| 7 | 任务去重 | DedupAndChangeTests（重复同步 duplicate_skipped，inserted=0） |
| 8 | 状态变化 | TaskCrudHttpTests + UiHttpSyncTests（pause→paused 落库；冒烟 MOCK-API-001） |
| 9 | wxid 完全匹配 | NodeRuleAndFieldTests + 旧 node_rule 44 项零回退 |
| 10 | wxid 不匹配 | NodeRuleAndFieldTests（007 拒绝） |
| 11 | 异常字段 | NodeRuleAndFieldTests（010 缺 message/011 时间非法/008 空/009 NULL） |
| 12 | 网络超时 | FaultInjectionTests（timeout 挂起→NETWORK；服务不可达→NETWORK） |
| 13 | 500 错误 | FaultInjectionTests（server_error→SERVER，本地任务保留） |
| 14 | 多次同步一致性 | DedupAndChangeTests（连续同步幂等） |
| 15 | SQLite 持久化 | UiHttpSyncTests（重开 Database 任务仍在）+ 冒烟 |
| 16 | UI 手动同步 | UiHttpSyncTests + windows 冒烟（21 条入库截图） |
| 17 | UI 自动同步 | UiHttpSyncTests（trigger_sync 后台线程经 HTTP） |
| 18 | 原有测试回归 | 全量 394 项 OK（旧 337 全保留） |

## 四、书面豁免（唯一 1 处）

- `tests/test_ui_framework.py:355`：窗口标题版本断言 "0.1.7"→"0.1.8"。属版本号数据适配（APP_VERSION 升级必然联动），非放宽业务断言；已注释标注。**其余旧测试零删除、零跳过、零放宽**；旧 test_connection"尚未配置真实接口"断言、status_label 不含"连接成功"断言、Key 不进日志断言全部原样通过。

## 五、测试过程问题如实记录

1. **MockDataStore 死锁**（实现缺陷）：create/update 持普通 Lock 重入 get_task 死锁 → 改 threading.RLock，冒烟复验通过。
2. **bad_json/timeout 响应后连接挂起**（实现缺陷）：HTTP/1.1 keep-alive 下客户端等待后续响应 → 响应后 close_connection=True。
3. **时间格式混合导致增量误判**（实现缺陷）：fixtures "+08:00" 与服务端 now "+0800" 混存，字符串比较把等于游标误判为大于 → data_store.canonical_iso 载入规范化，测试断言同步采用 "+0800" 口径。
4. 专项首跑前的断言口径修正（游标格式、节点改配后 mismatch 计数）在运行前完成，无"改断言迁就实现"情形；上述 1~3 均为修实现不放宽测试。
5. 专项日志中存在 ResourceWarning（HTTPError 对象隐式清理提示），不影响断言与结果，如实保留原始输出。

## 六、windows 真实平台冒烟（①实际运行通过）

- 独立启动模拟平台（随机端口）→ TaskPilot 保存配置后自动装配 HttpMockApiAdapter → **真实 HTTP 手动同步**：获取 26/入库 21 → 10 页截图 → HTTP pause MOCK-API-001 → 再同步 paused 落库（截图 12）→ 注入 500 → 同步页错误提示可见、本地 21 条任务零破坏（截图 13）→ test_mock_connection 文案校验（不含 Key、无"连接成功"）→ 最大化/还原/缩放（中央工作区 1280→1060）/安全关闭（hidden=True）。
- 13 张截图：docs/ui_screenshots_0.1.8/（125% DPI 真实渲染，1600×1000；最大化 1920×1001）。原始输出 docs/冒烟日志_TP-API-001.md。
- **④未验证**：人工桌面交互（鼠标点击/托盘/多显示器）、长时间运行稳定性。

## 七、五类标注汇总

- **①实际运行通过**：compileall、57 项专项、394 项全量、windows 冒烟（含真实 HTTP 同步/状态变化/故障注入/窗口操作）。
- **②自动化测试通过**：同上（offscreen GUI 自动化 + windows 原生冒烟脚本）。
- **③模拟环境验证**：全部同步/状态/异常链路均在本地模拟平台验证；企业微信发送仍为模拟（MockWeComSender）。**不是真实业务平台验证。**
- **④未验证**：真实 hnwb.net 平台 API（文档不可获取，能力未实现无从验证）；人工桌面交互；数小时级长稳。
- **⑤尚未实现**：真实 API 适配（RealApiAdapter 占位）、真实企微发送、推送回填/小程序跳转/真实通知、授权服务器、EXE、多 wxid、端到端 exactly-once、API Key 加密存储。

## 八、发送安全与单节点规则零回退证据

- 旧 send_safety 54 项 + node_rule 44 项 + reliability 37 项全部原样通过（含核验存活守卫、心跳/fencing、节点修改安全取消、needs_review 不自动重发）。
- 新增路径同样受保护：内容变更 allowed_from 白名单（sending/needs_review/终态只记日志）；wxid 变更不更新归属；未知状态置 paused 不执行；sending 中收到外部暂停/停止转 needs_review（既有 ExternalStatusService 路径）。
- API Key：源码/测试/日志/截图均为虚构演示 Key；掩码与不进日志断言原样通过；**明文存储问题保留在已知问题清单，未标记已解决**。
