# 测试报告：TP-UI-002 业务页面与 SQLite 数据服务集成（0.1.7）

- 日期：2026-12-22
- 分支：`feature/TP-UI-002-service-integration`（基线 `1ece6a7ac2fef5e27a5dbd05b2a2e74fd06b1baa`，含 TP-016+TP-UI-001，**均未审核**）
- 版本：0.1.7 开发测试版；数据库结构版本 **6（本轮零迁移）**
- 环境：Windows 10（19045）、Python 3.14.6、PySide6_Essentials 6.12.1；GUI 测试 `QT_QPA_PLATFORM=offscreen`，冒烟 `QT_QPA_PLATFORM=windows`（125% DPI 真实渲染）
- **状态：待审核，不认定正式通过，不合并 main/develop。**

## 一、测试命令与真实结果（全部实际执行）

| # | 命令（cwd=仓库根） | 结果 |
|---|---|---|
| 1 | `python -m compileall -q taskpilot tests main.py` | 通过（无输出，退出码 0） |
| 2 | `QT_QPA_PLATFORM=offscreen python -X utf8 -m unittest tests.test_ui_integration_tp002 -v` | **Ran 34 tests in 12.528s — OK**（原始输出：docs/原始新增测试日志_TP-UI-002.log） |
| 3 | `QT_QPA_PLATFORM=offscreen python -X utf8 -m unittest discover -s tests -v` | **Ran 337 tests in 87.260s — OK**（原始输出：docs/原始回归日志_TP-UI-002.log，62KB 逐条全文） |
| 4 | `QT_QPA_PLATFORM=windows python -X utf8 tp_ui_shots.py docs/ui_screenshots_0.1.7`（冒烟脚本） | **SMOKE_OK pages=11**；最大化/还原/缩放（1280→1060 设备像素）/安全关闭全部通过（docs/冒烟日志_TP-UI-002.log） |

分模块统计（以回归日志逐条计数核对）：core 27 / reliability 37 / stability 17 / gui 20 / node_rule 44 / send_safety 54 / api_sync 74 / ui_framework 30 / **ui_integration_tp002 34（新增）** = **337**。基线 303 项**零删除、零跳过、零放宽**。

## 二、测试过程问题与修复（如实记录，含失败记录）

1. **首跑卡死（测试缺陷，非实现缺陷）**：`test_manual_sync_gui_alive_and_task_visible` 首跑挂起超 10 分钟。根因：手动同步完成回调弹出"模拟同步结果"模态信息框，测试未加桩，offscreen 下模态阻塞事件循环。修复：等待段包 `QMessageBox.information/warning` 桩（**不放宽任何断言**）；卡死进程已终止。首跑该文件前 20 项通过后挂起，无虚假通过记录。
2. **发送记录外部编号搜索失败（实现缺陷）**：`test_search_by_task_id_external_group_and_filter` 断言失败 `AssertionError: 0 != 1`（完整失败输出见首跑记录，修复后日志为全通过版本）。根因：`repository.search_send_logs` 只匹配 `send_logs.external_task_id`，而 `add_send_log` 不写该列，按任务外部编号查历史记录搜不到。修复：查询增加 `OR t.external_task_id LIKE ?` 双来源匹配（repository.py:427-433）。**修实现而非放宽测试**；无表结构变更。
3. 修复后重跑：新增 34 项 OK → 全量 337 项 OK，一次通过，无失败无跳过。

## 三、旧测试适配（书面豁免，仅 1 处）

- `tests/test_ui_framework.py:355`：窗口标题断言 `"0.1.6"` → `"0.1.7"`。**豁免理由：版本号升级适配，非功能断言放宽**。其余 303 项断言原样保留。

## 四、五类验证状态标注

| 类别 | 内容 |
|---|---|
| **实际运行通过（真实 Windows 窗口）** | 冒烟：启动、十页导航切换、最大化/还原、窗口缩放、安全关闭（后台线程限时收尾）；11 张页面截图为真实 windows 平台渲染 |
| **自动化测试通过（offscreen 离屏）** | 337 项 unittest：真实 PySide6 控件 + 真实 SQLite/服务层驱动；不等同真实桌面人工交互 |
| **模拟数据验证** | 同步全链路 MockTaskAdapter；发送全链路模拟发送器；截图演示数据与假 Key（sk-DEMO-FAKE-KEY-not-real-0000，非真实凭据） |
| **未验证** | 真实桌面长时间运行、托盘人工交互、多显示器/高 DPI 组合人工验收 |
| **尚未实现** | 真实外部平台 API、真实企业微信发送、键鼠模拟发送引擎、授权服务器/离线 7 天/防时间回拨、EXE 发布、多 wxid、严格 exactly-once、API Key 加密存储 |

## 五、任务书 §5 十二项验收对照

| # | 验收项 | 覆盖测试（tests/test_ui_integration_tp002.py） | 结果 |
|---|---|---|---|
| ① | 工作台统计与 SQLite 一致 | DashboardStatsConsistency 3 项（六卡片==dashboard_stats、状态变化刷新、空态零值+空提示） | 通过 |
| ② | 任务列表/搜索/筛选/详情 | TaskListSearchFilterDetail 4 项（外部编号+标题搜索、状态筛选、详情含创建时间、paused/stopped/needs_review 展示） | 通过 |
| ③ | Mock 同步后页面可见新任务 | MockSyncGuiResponsive.test_manual_sync_gui_alive_and_task_visible（同步后任务入库+七项统计文案） | 通过 |
| ④ | API 配置保存重启保留 | ApiConfigPersist 3 项（重开 Database 配置保留+掩码、清空、Key 不进日志文件） | 通过 |
| ⑤ | 群配置增改启停删 | GroupCrud 4 项（CRUD+删除二次确认 No 不删/Yes 删+操作记录、重复新增拒绝、启停与 resolve 三态安全、操作记录重开保留） | 通过 |
| ⑥ | 发送记录可查询 | SendLogQuery 2 项（任务ID/外部编号/群名搜索+结果筛选+模拟标注、任务详情入口） | 通过 |
| ⑦ | 核验走真实 ReviewService | ReviewRealService 4 项（无租约两操作状态正确+retry_count 不变+核验日志、**存活租约拒绝核验保持 needs_review+按钮恢复+释放后放行**、原因必填由服务层强制） | 通过 |
| ⑧ | 节点 wxid 规则零回退 | NodeRuleIntact 3 项（change_node 清扫不匹配+变更记录展示、空/NULL/空格/不匹配拒绝、未配置全拒） | 通过 |
| ⑨ | 异常时 UI 不崩溃 | ErrorHandling 7 项（工作台/记录/核验/节点/群配置/同步/任务列表加载抛异常→统一提示不崩溃） | 通过 |
| ⑩ | 后台同步时 GUI 可操作 | 同③：0.3s 慢适配器同步期间 QTimer 计数>5 证明事件循环存活、按钮禁用防重复、页面可切换；test_duplicate_sync_skipped_restores_button 验证 busy 跳过也恢复按钮 | 通过 |
| ⑪ | 旧库升级历史保留 | LegacyUpgradeUi 1 项（真实 v5 结构→重开自动迁移 v6→日志零丢失+任务/记录页可见历史） | 通过 |
| ⑫ | 原有测试全部回归 | 全量 discover 337 项 OK（303 基线全保留） | 通过 |

## 六、安全与数据纪律核查

- 单节点 wxid：空/NULL/纯空格/不匹配/未配置全拒（专项+基线 node_rule 44 项全过）。
- 发送安全：授权/租约/心跳/fencing/核验存活守卫/节点修改安全取消**零改动零回退**（send_safety 54 项全过）；UI 核验按钮不绕过 ReviewService，执行者存活时核验被拒且状态不变。
- API Key：密码形式输入、掩码展示、不进日志（专项断言日志文件与界面表格）；仓库无真实密钥（提交前扫描确认，演示 Key 均为标注的假凭据）。
- 模拟≠真实：工作台/同步/记录/核验/授权页均有"模拟/未接入"标注；不存在伪造连接成功。
- 防重复点击：手动同步（含 busy/skipped/error 全路径恢复按钮）、群配置保存/增改删、核验两操作（finally 恢复）。
- 零数据库迁移：操作记录存 `api_task_group_config` JSON 内（上限 200 条），无 DDL；v5 旧库升级路径专项验证。

## 七、原始日志索引

- docs/原始回归日志_TP-UI-002.log（337 项逐条，62,098 字节）
- docs/原始新增测试日志_TP-UI-002.log（34 项逐条，13,191 字节）
- docs/冒烟日志_TP-UI-002.log（SMOKE_OK+11 张截图尺寸清单）
- 截图：docs/ui_screenshots_0.1.7/（01_工作台 … 11_最大化_工作台，共 11 张 PNG）

注：`.gitignore` 排除 `*.log`，上述 .log 原件不入 Git、随 ZIP 交付；入 Git 的逐字全文副本为 docs/测试日志_TP-UI-002.md（337 项）、docs/新增测试日志_TP-UI-002.md（34 项）、docs/冒烟日志_TP-UI-002.md（代码块封装，内容与原件一致）。

## 八、交付包解压独立复验（真实执行）

- ZIP：TaskPilot_开发测试版_0.1.7.zip（127 文件 / 2,904,952 字节 / MD5 `599191743f4cf5c975af531c3b9a33da`）。
- 全新临时目录解压后独立运行：全量 offscreen **Ran 337 tests in 83.804s — OK**；windows 冒烟 **SMOKE_OK pages=11**（最大化/还原/缩放/安全关闭 OK，11 张截图生成）。交付包可独立解压运行，验收成立。