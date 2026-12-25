# TaskPilot 迭代日志

> **文档性质**：永久历史记录，只在末尾追加，不覆盖。  
> 当前项目状态快照归 PROJECT_STATUS.md 管理。  
> 每条记录包含完整信息（日期、分支、commit 范围、修改摘要、测试、交付物）。

---

## 早期迭代摘要索引

> 以下为早期迭代摘要，非完整记录。仅供快速定位，详细内容需查阅对应 Git commit。

| 任务编号 | 版本 | 摘要 |
|----------|------|------|
| TP-015-FIX01 | 0.1.5.1 | 三项 P0 安全修复（执行序号/心跳超时/授权恢复） |
| TP-016 | 0.1.6 | API 同步基础与外部任务标准对象 |
| TP-UI-001 | 0.1.6 | 正式版 UI 框架（导航/工作台/主题） |
| TP-UI-002 | 0.1.7 | UI 与 SQLite 数据服务集成 |
| TP-API-001-R3 | 0.1.8 | 模拟平台 API 与真实 HTTP 适配 |
| TP-INT-001 | 0.1.9-INT1 | 集成分支合并与回归测试 |
| TP-UI-STD-002 | 0.2.0 | 全页面 UI 重构 + 第二轮视觉修正 |

---

## 正式迭代记录

> 以下为正式迭代记录，按时间从早到晚，只在末尾追加。

### 2026-12-23 | TP-DOC-002 文档规范建设

- **任务编号**：TP-DOC-002
- **分支**：feature/TP-UI-STD-002-ui004-redesign
- **基准 Commit**：ad309e04315a853cbe2f7f3a2b2edbadd4ccaa28
- **最终 Commit**：819a6d51012a1d07a489e1af5600247a2596f2b7
- **修改摘要**：
  - AI_DEVELOPMENT_RULES.md V1.0→V2.0（追加 §6.6 + §8-§13）
  - 新建 PROJECT_STATUS.md、ITERATION_LOG.md、ITERATION_REPORT_TEMPLATE.md
  - 新建 TP-DOC-002 任务记录、TP-UI-006 V1.2 任务书
  - 新建/更新交接区 README.md 和 archive/INDEX.md
- **交接文件**：H-004→H-005→H-006→H-007→H-008（五轮审核修订）
- **测试**：L1 文档专项检查（§1-§7 保留验证、新增章节完整性检查）
- **交付物**：8 个文档文件
- **遗留问题**：无

### 2026-12-23 | TP-UI-006 V1.2 UI 缺陷整改

- **任务编号**：TP-UI-006 V1.2
- **分支**：feature/TP-UI-STD-002-ui004-redesign
- **基准 Commit**：893d50435296b9b9d67d18068566c80685c28d71
- **最终 Commit**：9dd083590dffca49158e364bb43a090b33487278
- **修改摘要**：
  - D-001：工作台进度卡分数/百分比/图例添加最小宽度和换行，防止最大化时裁切
  - D-002：群配置映射编辑栏拆为两行（输入行+操作行），防止窄窗口挤压裁切
  - D-003：平台同步操作栏拆为两行（主要操作+辅助操作），防止按钮过多重叠
  - D-004：系统状态六宫格空状态显式标注未接入/未获取，消除空白块
  - D-005：窗口与 DPI 适配——验证现有窄窗口阈值 1100px 和标签页切换逻辑，无需修改
  - D-006：侧栏深蓝渐变——验证 QSS 已正确应用 qlineargradient，无需修改
  - D-007：侧栏次要文字对比度提升（#7E8CA8→#A0ADCA），确保深蓝底可读性
- **修改文件**：
  - taskpilot/ui/pages/dashboard_page.py（D-001/D-004）
  - taskpilot/ui/pages/group_page.py（D-002）
  - taskpilot/ui/pages/sync_page.py（D-003）
  - taskpilot/ui/styles/theme.py（D-007）
- **测试**：717 项全量回归测试全部通过（L1+L2+L3）
- **交付物**：TaskPilot_开发测试版_0.2.1.zip（SHA256: 57b392cff8a4f34d971d92613739d4963cd1a6967ce439839ad25c6cb1ab1087）
- **截图**：12 张真实运行截图（real_screenshots/）
- **遗留问题**：无

### 2026-12-24 | TP-API-002 hnwb 接入加固与契约盘点（本地开发，未提交）

- **任务编号**：TP-API-002（TP-ROADMAP-001 §73-77）
- **分支**：feature/TP-UI-STD-002-ui004-redesign（工作区本地开发，按用户指令暂不提交 Git）
- **基准 Commit**：1369fed（本地 HEAD，完整 SHA 待提交后回填，不猜测）
- **修改摘要**：
  - 新建 docs/API契约与阻塞项清单_TP-API-002.md：十一项契约模板×2平台证据等级+阻塞清单（B-H1~H7/B-S1~S6/B-A1~A2）；WebSearch 确认两平台无公开接口文档，真实联调挂阻塞
  - HnwbReadonlyClient 退避重试加固（max_retries=3/backoff 0.5s/上限 8s；429 支持 Retry-After 优先、超 cap 放弃；AUTH/FORMAT 不重试；耗尽含尝试次数；Key 不泄漏）
  - RealApiAdapter 分页保护对齐 sxjob R3 §5（部分进度诊断/offset 回显校验/重复页检测/跨页去重/max_records=20000）
  - 夹具豁免修订：r1 基类与超时用例显式 max_retries=0；r3 两平台隔离断言改为实例配置独立性验证
- **测试**：新增 tests/test_tp_api_002.py 23/23 通过；受影响四套件回归 249/249 通过；全量 917 项中 4 项失败为工作区 UI 遗留断言（210px 侧栏/_icon_label×2/license note 文案，与本轮改动文件不相交，待 TP-UI 线处理）
- **交付物**：docs/development_tasks/TP-API-002_实现说明.md、docs/测试豁免记录_TP-API-002.md
- **遗留问题**：真实联调阻塞项依赖平台方材料（见契约清单 §4）；hnwb 成功码 0/200 口径待真实样例裁定；全量回归 4 项 UI 遗留失败
- **验收口径**：本地加固完成＋真实接入挂阻塞，**未标记"真实 API 接入完成"**

---

## 2026-12-24 | TP-CALLBACK-001 内部事件/回调契约（本地开发，未提交）

- **任务编号**：TP-CALLBACK-001（TP-ROADMAP-001 §79-82）
- **分支**：feature/TP-UI-STD-002-ui004-redesign（工作区本地开发，按用户指令暂不提交 Git）
- **基准 Commit**：6f7f8becbb6d67ba786c23e90b7253093e31b6e8（本地 HEAD）
- **修改摘要**：
  - 新建 taskpilot/services/event_bus.py：EventBus（订阅/退订/通配、逐订阅方错误隔离、event_id LRU 幂等去重、event_version 单调乱序依据、回调重入深度保护、双层脱敏＝键剔除 sanitize_payload＋字符串值 sanitize_text）、publish_license_state_change（迁移才发布）、WebhookForwarder（模拟转发适配层，simulated=True，重试≤3+幂等+耗尽落 pending）
  - SyncService/scheduler 构造新增可选 events=None（缺省零行为变化）；同步完成/失败、调度逐任务状态变化、发送结果（仅进入发送环节）、节点/授权门控 system.error 四类发布点，全部位于核心事务提交之后
  - 事件负载五类：task.sync.completed / task.sync.failed / task.status_changed / task.send.result / license.state_changed / system.error（含 simulated 如实标注）
- **测试**：新增 tests/test_tp_callback_001.py 26/26 通过；受影响四套件 172/172 通过；全量 943 项仅 4 项既有 UI 遗留失败（与本轮改动文件不相交，基线一致）
- **交付物**：docs/development_tasks/TP-CALLBACK-001_事件契约.md、docs/development_tasks/TP-CALLBACK-001_实现说明.md、docs/test_logs/test_TP-CALLBACK-001_20261224.log、docs/ai_handoff/qwen_to_chatgpt/H-010-TP-CALLBACK-001-实现交接.md
- **遗留问题**：外部真实 Webhook 未接入（对端契约缺失挂阻塞，仅内部总线+模拟层）；UI 层事件接线归 TP-NOTIFY-001；全量回归 4 项 UI 遗留失败
- **验收口径**：内部事件/回调契约本地完成＋外部 Webhook 挂阻塞，**未标记"真实外部回调已接入"**

---

## 2026-12-24 | TP-NOTIFY-001 通知机制（本地开发，未提交）

- **任务编号**：TP-NOTIFY-001（TP-ROADMAP-001 §84-87）
- **分支**：feature/TP-UI-STD-002-ui004-redesign（工作区本地开发，按用户指令暂不提交 Git）
- **基准 Commit**：6f7f8becbb6d67ba786c23e90b7253093e31b6e8（本地 HEAD）
- **修改摘要**：
  - 新建 taskpilot/services/notify_service.py：NotificationService 规则引擎（订阅事件总线五类事件→六分类通知；渠道/分类开关、重复抑制 dedup_key+窗口合并计数、每分类每分钟限频、按日去重授权到期预警；标题正文 sanitize_text+硬截断，敏感内容不入通知；全量异常隔离绝不影响任务执行）
  - 数据库 SCHEMA_VERSION 8→9：新增 notifications 表（pending/shown/read 三态+suppress_count）与 idx_notify_status/idx_notify_dedup 两索引；_migrate_8_to_9 迁移+空库补播 notify_config 种子
  - UI 接线：main_window 装配 EventBus→NotificationService（与 sync/scheduler 同总线）、授权状态迁移发布点+到期预警挂 _refresh_license_badges、QTimer 3s 轮询 pending→托盘气泡（级别映射）+未读徽标；topbar 铃铛按钮+徽标+notification_requested 信号；新建 components/notify_center.py（NotificationDialog 通知中心+NotifySettingsDialog 设置）；theme.py 追加 TopBarBell 样式
- **测试**：新增 tests/test_tp_notify_001.py 30/30 通过（5.31s）；受影响回归（callback+api_sync+scheduler+r3+set）198/198 通过；全量 973 项仅 4 项既有 UI 基线失败（与本轮改动文件不相交，基线一致）；tests/test_tp_set_001.py 两处断言按 v9 口径同步更新
- **交付物**：docs/development_tasks/TP-NOTIFY-001_实现说明.md、docs/test_logs/test_TP-NOTIFY-001_20261224.log、docs/ai_handoff/qwen_to_chatgpt/H-011-TP-NOTIFY-001-实现交接.md、offscreen 截图 3 张（tmp_notify_*.png，证据受限环境产物）
- **遗留问题**：外部 IM 渠道（企微/飞书推送）未接入（对端契约缺失挂阻塞，未伪造）；通知过期清理策略归 TP-OPS-001；全量回归 4 项 UI 遗留失败
- **验收口径**：应用内通知+系统托盘本地完成＋外部渠道挂阻塞，**未标记"企微/飞书通知已接入"**；offscreen 截图非真机桌面效果，已如实声明

---

## 2026-12-24 | TP-OPS-001 运维加固（本地开发，未提交）

- **任务编号**：TP-OPS-001（TP-ROADMAP-001 §89-92）
- **分支**：feature/TP-UI-STD-002-ui004-redesign（工作区本地开发，按用户指令暂不提交 Git）
- **基准 Commit**：6f7f8becbb6d67ba786c23e90b7253093e31b6e8（本地 HEAD）
- **修改摘要**：
  - 新建 taskpilot/services/backup_service.py：BackupService（SQLite backup API 一致性快照→.part→os.replace 原子改名；落盘算 SHA-256 写 backup_index.json 清单；磁盘余量<库大小+50MB fail closed；verify_backup＝存在+SHA+quick_check；restore_backup 强制先校验→自动 pre_restore 安全副本→copy2 覆盖→清 -wal/-shm→恢复后 quick_check；prune 保留最近 10 份文件、清单标 status=pruned 历史不丢；OpsError 脱敏异常）
  - 新建 taskpilot/services/ops_service.py：startup_self_check（数据目录可写探针/库 quick_check/磁盘<50MB 告警，不抛不阻断）、collect_diagnostics（环境/数据库/磁盘/日志/备份/调度六节独立容错，update 固定 not_configured 如实声明，调度子项异常仅记类型名）、check_integrity、list_log_files、read_log_tail（≤300 行/≤1.5MB 截断读）
  - 新建 taskpilot/ui/components/ops_panel.py：OpsPanelDialog 三 Tab（运行诊断/备份与恢复/运行日志），恢复二次确认+提示重启；设置页底部新增「运维诊断…」入口
  - app.py：sys.excepthook 全局未捕获异常兜底（logging taskpilot.crash + sanitize_text 弹窗）；启动时 startup_self_check 告警写日志
- **测试**：新增 tests/test_tp_ops_001.py 32/32 通过（3.916s，首跑 1 项为测试自身 mtime 断言缺陷已修复；顺带修复 backup_service 句柄泄漏 ResourceWarning）；定向回归（set+callback+notify）77/77 通过（13.130s）；全量 discover 1005 项仅 4 项既有 UI 基线失败（与本轮改动文件不相交，基线一致）
- **交付物**：docs/development_tasks/TP-OPS-001_实现说明.md、docs/test_logs/test_TP-OPS-001_20261224.log、docs/ai_handoff/qwen_to_chatgpt/H-012-TP-OPS-001-实现交接.md
- **遗留问题**：软件更新检查功能本体未开发（更新服务器未上线，属 TP-REL-001，诊断如实标注 not_configured，未伪造）；备份目录自定义/日志过滤留后续；全量回归 4 项 UI 遗留失败
- **验收口径**：备份恢复/自检/诊断/日志/异常兜底本地完成；更新检查**未实现**仅落如实口径，**未标记"软件更新功能已完成"**



## 2026-12-24 ｜ TP-REL-001 —— Windows 打包与发布验收（0.2.1 候选版）

- **任务**：TP-ROADMAP-001 阶段 11（最终阶段）——Windows EXE 打包、首次启动冒烟、产物哈希、兼容性矩阵、全流程串测、发布文档。
- **变更**：
  - `taskpilot/config.py`：`APP_VERSION` 0.2.0 → **0.2.1**（候选版注释同步）。
  - 版本断言同步 3 处：`tests/test_tp_int001.py` L71、`tests/test_ui_framework.py` L360、`tests/test_ui_std002_redesign.py` L285-287（未删断言、未放宽口径，仅同步版本号）。
  - 新增打包配置产物：`dist/TaskPilot_0.2.1/`（onedir，204 文件，约 101MB）、`dist/TaskPilot_0.2.1_win64_portable.zip`（42,141,479 B）。
- **构建**：`python -m PyInstaller --noconfirm --clean --windowed --name TaskPilot_0.2.1 main.py`，PyInstaller 6.22.3 + Python 3.14.6 + Win10 Home 19045，exit 0，耗时约 155s。无外部资源依赖（全仓 `sys._MEIPASS` 核查为空），未使用 `--add-data`。
- **测试（发布验证，非 unittest）**：
  - EXE 冒烟：临时 `TASKPILOT_DATA_DIR` 启动 → 进程存活（PID 7264）→ `taskpilot.db`（118,784 B）与 `logs/taskpilot.log`（1,453 B）生成 → schema v9 建库日志 + 5 路事件订阅 + 调度 fail-closed 门控（每 5s WARNING）+ 通知抑制合并 → `taskkill //F` 终止，`tasklist` 归 0 → 临时目录清理。无 ERROR/traceback/闪退。
  - 产物 SHA-256 真实计算：EXE `ef61ce6216a3495bd939dfd324c58a5c8b180ec7c40d6ffa50a29a6b4b014e1f`；zip `51e99974ab038052236ec262efd0ab86c62f7dfd2ff0dcca594ee0a152af9422`。
  - 全量回归（unittest discover，后台 proc_543）：结果见 `docs/test_logs/test_TP-REL-001_20261224.log`。
  - 版本相关套件回归：74 项仅既有 4 项 UI 基线失败（无新增）。
- **交付物**：`docs/development_tasks/TP-REL-001_实现说明.md`、`docs/test_logs/test_TP-REL-001_20261224.log`、`docs/ai_handoff/qwen_to_chatgpt/H-013-TP-REL-001-实现交接.md`、CHANGELOG 0.2.1 候选版条目。
- **遗留问题**：①安装包（Setup/MSI）未实现，仅 onedir 绿色版+zip；②兼容性矩阵未验证项：干净环境/非管理员/空格路径/杀软误报/断网/升级回滚/DPI 打包态（中文路径为部分验证——本机构建与冒烟路径含中文，正常）；③真实企微发送未实现（Mock，SIMULATED 强标注）；④真实平台带 Key 联调挂阻塞（密钥待安全渠道）；⑤外部 IM 渠道挂阻塞；⑥自动更新未实现（服务器未上线，诊断 `not_configured`）；⑦既有 4 项 UI 基线失败。
- **验收口径**：本阶段为**本地开发完成**，0.2.1 为**候选版本**，**未宣称正式发布或验收通过**。总路线 11 阶段本地开发全部完成，等待用户确认后统一提交 Git，再由 ChatGPT 独立总验收。

## 2026-12-24 ｜ sxjob 专项 —— 真实接口调用失败排查（HTTP 422 / code=90006，只读轮）

- **任务**：以成功客户端（GET /openapi/job/list + x-api-key，返回 total=1155）为基准，十项对照排查 TaskPilot 测试连接/手动同步失败根因；约束：只读分析、不改代码、不输出 Key 明文、仅真实只读 GET。
- **根因（已真实复现证实）**：本机库 api_config_sxjob.base_url 被存为完整业务接口地址 `https://www.sxjob.net/openapi/job/list`，`SxjobReadonlyClient._get`（sxjob_api_adapter.py L139+L246）再拼 `/job/list` → 实际请求 `.../job/list/job/list` → 平台回 HTTP 422＋code=90006"该密钥无权访问此接口"；`BUSINESS_AUTH_CODES` 归类逻辑（L160-165）把该场景误报为"API Key 无权限"。**Key 本身有效**（A/B 取证：同一 Key 请求正确 URL → code=200、total=1155 与成功客户端一致），非平台未开权限、非鉴权代码错误。
- **取证**：真实只读 GET 两次（tmp/sxjob_ab_repro.py，Key 仅 DPAPI 内存解密使用、未打印未落盘）。A=正确 URL→200/200/total=1155；B=当前拼接→422/90006。逐字输出见 `docs/test_logs/sxjob_AB复现_20261224.log`。
- **十项对照结论**：GET 方法/x-api-key 头/limit-offset 分页/首次 20-0/code-data-list 解析/未混淆 openapi.json/测试连接与同步共用 `_get` 共 7 项合规；命中 3 项——URL 重复拼接（根因）、422/90006 误归类 AUTH、validate_base_url 无路径防呆（把完整业务 URL 当根地址保存无校验）。
- **修复方案（仅建议，待 ChatGPT 审核，本轮零代码改动）**：适配层 `__init__` base_url 防呆剥回根地址（约 6 行）＋服务层保存提示＋sync_page 占位文案补充；不改鉴权逻辑。用户侧零代码规避已验证可行（界面地址改回 `https://www.sxjob.net/openapi` 重新保存即连通）。
- **交付物**：`docs/排查报告_sxjob专项_422-90006.md`、`docs/test_logs/sxjob_AB复现_20261224.log`、`docs/ai_handoff/qwen_to_chatgpt/H-015-sxjob专项-422-90006-排查交接.md`。
- **编号说明**：原拟用 H-014，但推送前发现远程分支已有 ChatGPT 侧提交 c4c0eab（`docs/ai_handoff/chatgpt_to_qwen/H-014-TP-0.2.1-独立总验收意见.md`，结论"暂不通过独立总验收"，并要求后续交接从 H-015 起）——按其指令本交接改用 **H-015**，不覆盖对方文件。
- **遗留**：修复实施与单测待 H-015 审核通过后进行；工作区其余未提交改动（UI 布局/logo）仍按用户指令待确认后统一入库；ChatGPT 总验收整改项（H014-01 数据库恢复并发安全、H014-02 调度暂停竞态、H014-03 四项过期回归断言、H014-04 项目状态文档、H014-05/06 交付证据补齐、H014-07 产物独立复核）待用户确认后逐项处理。
- **修复实施追加（同日，用户提供成功客户端 C# 源码并明确要求参考其调用逻辑）**：适配层新增 `_normalize_base_url` 防呆剥回根地址＋默认超时 10→15 秒对齐参考（sxjob_api_adapter.py，仅 sxjob 生效，hnwb 零变化）；`save_config` 误填完整接口路径时记 warning 不阻断保存；sync_page 占位文案补充根地址提示；`tests/test_tp001r3.py` 新增 SxjobBaseUrlNormalizeTests 6 用例（make_adapter 夹具支持覆盖 base_url，未显式传入行为不变），定向回归 test_tp001r3+test_real_api_tp001r2 **150/150 OK**；本机现有误填配置端到端真实只读验证通过（规范化剥回根地址、health_check 通过、code=200/total=1155/limit=20/offset=0/list=20 条，与成功客户端逐项一致）。鉴权逻辑（X-Api-Key 头、BUSINESS_AUTH_CODES 错误分类）零改动。按用户"暂停提交 git"指令，本修复留在工作区未入库。


## 2026-12-25 ｜ TP-SXJOB-FILTER-001 —— 泗县招聘网职位筛选与测试拉取（+真实发送新增需求，同轮入库）

- **任务**：按任务书四阶段原则（筛选→导入→群分配→真实发送）实现 sxjob 职位筛选工作台；期间用户新增「真实发送」需求（键鼠模拟人工发送企业微信群，参考其提供的 C# ToolSender 设计），同轮开发并真机实测。
- **变更**：
  - 新增 `taskpilot/services/job_filter_service.py`（480 行，条件模型/白名单映射/服务端-本地筛选边界/分页拉取/企业去重/FilterResult）、`taskpilot/ui/dialogs/job_filter_dialog.py`（545 行，测试拉取/导入确认 UI）、`tests/test_tp_sxjob_filter_001.py`（34 项）。
  - `sxjob_api_adapter.py`：SXJOB_QUERY_WHITELIST 12 参数白名单 + H-015 修复（_normalize_base_url 防呆、超时 15s；鉴权逻辑零改动，hnwb 零变化）。
  - `migrations.py`：幂等补播 `sxjob_filter_config` 单键 JSON（零 DDL、不升 SCHEMA_VERSION）。
  - 新增 `taskpilot/services/wxwork_auto.py`（290 行）+ `tests/test_tp_realsend_001.py`（16 项）：真实发送链路（RoutingSender 按 real_send_enabled 路由；未映射一律拒绝；submitted 前异常可重试、之后 needs_review 绝不自动重发；审计 CSV 不落正文）。排障三轮：64 位 ctypes 句柄截断致假成功（_declare 全量类型声明+剪贴板读回校验）；前台校验误判（ensure_foreground）；Esc 致企微最小化（移除 Esc，对齐参考实现）。
  - UI 优化（用户反馈）：系统设置去重叠；群配置/同步/核验/节点/授权页左右分区；核验/节点/授权文字说明对齐发送记录样式；logo 换原图铺满；工作台隐藏系统运行状态卡与底部节点控制栏（setVisible(False)，逻辑保留）。
  - 打包：`TaskPilot_0.2.1.spec` datas 含 assets、icon；`config.py` 新增 resource_path。
- **取证**：12 白名单参数真实 GET 全部生效（基线 total=1157，见实现说明 §2）；真机发送 #1171/#1172 审计 OK/completed，用户确认进群且窗口不再最小化。
- **测试**：L1 filter 34/34、realsend 16/16；L2 send_safety+node_rule+reliability 135/135；int001+ui_framework+workbench+filter 105 项仅 1 既有基线失败（license 断言，H-014 对象）。日志 `docs/test_logs/test_TP-SXJOB-FILTER-001_20261225.md`（SHA-256 d0a912061ef7ddad065518f7adb3bf12f22caf7b53c171a7b4f7cb351b1ac8a6）。GUI 截图 7 态 `docs/ui_screenshots_filter_001/`。
- **交付物**：实现说明、操作手册、测试日志、截图、H-016 交接。
- **遗留**：subarea/category/region 无字典接口需手填 ID；搜索结果首命中名称二次核对未做（相似群错发风险）；全量分页截断；H-014 整改项待处理。
- **验收口径**：开发完成+实测通过，**未宣称验收通过**，等待 ChatGPT 独立复审。

## 2026-12-26 ｜ TP-ARCH-001 —— 第一阶段只读架构对照审查（零业务代码改动）

- **任务**：按 ChatGPT 任务书（9657d23 入库，基准 e084a43 版）执行第一阶段：产品业务模型纠偏对照与现有架构审查；用户指令"按任务书启动，不需要 ChatGPT 审核（指本轮交付前置审核）"。边界：只读审查，不重构业务代码，不动 H-014 整改对象。
- **方法**：完整阅读任务书/AI_DEVELOPMENT_RULES V1.0/H-014；31 页参考产品说明（桌面 DOCX，58 张 AutoGo 截图）逐图盘点为文字事实；对 tasks 表/调度器/发送链/筛选服务/模板/授权/备份全链路逐条取证（文件:行号）；基准 HEAD `9c3e3af1bbe88b2b347f43b07858171e5546f58e`（远程/本地/工作区三项独立核验一致）。
- **核心结论**：①无独立职位数据池，sxjob 职位导入直写 tasks（repository.py:35），职位与发送任务混表，external_task_id 全表 UNIQUE 无平台命名空间；②任务级配置缺失——B 任务级筛选/F 配额/G 轮换/H 同群间隔/I 拟人化均 ❌（H/I 三层全无），✅仅 J 安全链；③31 页文档中竞品**无**"同群前后两消息间隔"独立配置，H 为 TaskPilot 需显式新建能力；"内容小变化"类涉规避检测列入产品决策禁止照搬，GLR/OCR 名称校验属防错发可借鉴方向；④FILTER-001 影响分析：本分支仅落地阶段1（筛选+只读测试拉取，弹窗明示保存≠导入），无代码级冲突，最小修订=阶段2 改导入职位池、阶段3 改任务级目标群+轮换，全部既有代码与 34 项测试保留复用；⑤H-014 交叉检查：01/02/03 ❌未整改、04 🟡部分、05/06 ❌未补、07 🟡无 0.2.1 正式 Tag 符合禁令但产物 SHA 未独立复核；建议 H014-01/02/03 为一切后续开发前置（H/I 引入会放大暂停竞态窗口）。
- **测试**：全量 `QT_QPA_PLATFORM=offscreen PYTHONPATH=tests python -m unittest discover -s tests -p "test_*.py"`：**Ran 1061 in 599.328s，failures=4, errors=0, skipped=8**。较 H-014 基线 1005 项新增 56 项（FILTER-001 34+真实发送 16 等），4 项失败与 H-014 完全同名同因（过期断言，H014-03 对象），无新增回归；未删除/skip/放宽任何测试。GUI 为 offscreen 受限证据。日志 `docs/test_logs/test_TP-ARCH-001_20261226.md`（49,812 字节，SHA-256 `64966ca6ceb276974f5f595063194d59d328b63ba5f774354f5c3a97e7f427c1`，已脱敏）。
- **交付物**：`docs/development_tasks/TP-ARCH-001_现有架构对照审查报告.md`（12 项内容+P0~P6 最小改动路线+9 项产品决策清单）、`docs/test_logs/test_TP-ARCH-001_20261226.md`、`docs/ai_handoff/qwen_to_chatgpt/H-017-TP-ARCH-001-架构对照审查交接.md`（H-015/H-016 已占用顺延 H-017，不覆盖既有交接）；PROJECT_STATUS 同步更新（含 H014-04 指出的 ISS-001/ISS-004/授权口径修正）。
- **遗留**：H-014 七项整改照旧开放；报告 §10 九项决策问题待产品负责人；测试遗留任务 #1169~#1172 数据库记录清理待确认。
- **验收口径**：第一阶段审查交付完成，**未宣称验收通过**；0.2.1 维持候选版、禁止正式发布。
