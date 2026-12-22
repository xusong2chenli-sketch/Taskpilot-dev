# 测试报告：TP-UI-001 界面框架轮（0.1.6 增量）

执行日期：2026-12-22（Asia/Shanghai）
环境：Windows 10 Home 19045 / Python 3.14.6 / PySide6_Essentials 6.12.1 + shiboken6 6.12.1
分支：feature/TP-016-api-sync-foundation（基线 58219f7c5ed89ce605ed9b80816d941b1357357e）
本轮提交：feat(ui) `3669f373409bc46499d2ac98e62781d7c2d9154b`；test(ui) `b20e22537acf0aa04688253a4aa321e87194c067`；文档收口提交以远程最新 HEAD 为准。

## 一、执行命令与真实结果

| 命令 | 结果 |
|---|---|
| `python -m compileall -q taskpilot tests main.py` | 通过（0 错误） |
| `python -X utf8 -m unittest tests.test_gui tests.test_api_sync -v`（壳重构后先行回归） | Ran 94 tests OK（20.740s） |
| `python -X utf8 -m unittest tests.test_ui_framework -v`（QT_QPA_PLATFORM=offscreen） | Ran 30 tests OK |
| `python -X utf8 -m unittest discover -s tests -v`（全量，offscreen） | **Ran 303 tests in 69.286s — OK**（0 失败/0 错误/0 跳过） |
| windows 真实平台冒烟+截图脚本（QT_QPA_PLATFORM=windows） | SMOKE_OK：启动显示/十页切换/最大化还原/1280→1024 缩放/安全关闭（后台线程停止后窗口隐藏）全部通过；11 张页面截图落盘 |

全量 303 项构成：core 27 + reliability 37 + stability 17 + gui 20 + node_rule 44 + send_safety 54 + api_sync 74 + **ui_framework 30（本轮新增）**。
原始逐条日志：docs/测试日志_TP-UI-001.md（474 行全文，未删节）。

## 二、新增专项 tests/test_ui_framework.py（30 项，全部实际运行通过）

| 测试类 | 项数 | 覆盖 |
|---|---|---|
| NavigationTests | 5 | 导航结构与任务书一致；默认页 dashboard；十页逐一切换可达；点击导航按钮切换；STATUS_LABELS 与组件唯一定义同对象 |
| ThreadAndConnectionTests | 2 | 页面切换前后 QThread/Database 对象集合不变、runner.thread 同一、十页共享同一 repo（不重复建连接/起线程） |
| DashboardRealDataTests | 3 | 五卡片数值=repo.dashboard_stats 且随真实数据变化；最近任务双击→任务详情（行 ID 断言）；运行状态含节点 wxid 与模拟标注 |
| ApiKeySafetyTests | 4 | Key 掩码展示且日志文件/同步日志表无明文；输入可见性切换；测试连接 ok=False 且无"连接成功"字样；同步页含"模拟"标注 |
| TaskPageFilterTests | 2 | 计划时间区间筛选命中/排除；空数据提示切换 |
| GroupConfigTests | 2 | 群名修改记录 updated_at 并展示；无映射时外部群名不等同企微群名（unmapped） |
| HistoryAndScheduleTests | 2 | 发送记录结果筛选+关键词查询；发送计划只读排序展示 |
| ReviewSafetyUiTests | 2 | needs_review 任务列表展示；执行者存活时核验操作被安全拒绝且状态不变 |
| WindowBehaviorTests | 8 | 默认 1280×800 与标题；最大化/还原；默认 close_action=exit 直接走安全关闭；tray 分支隐藏且后台线程存活；ask 取消保窗；托盘不可用回退最小化；ui_settings 持久化+新窗口重载；授权页开发测试标注 |

## 三、旧测试适配与豁免

**本轮零适配、零豁免**：旧 273 项测试未删除、未跳过、未放宽任何断言，全部原样通过。
（历史轮次的书面豁免记录见 docs/测试报告_0.1.6.md 第三节，原样有效。）
兼容性处理说明：人工核验页保留"待核验任务"按钮调用既有 win.open_review() 入口，满足 test_send_safety 既有入口断言，无需改动旧测试。

## 四、测试过程问题与修复（如实记录）

1. TaskPage 缺 refresh() 导致 switch_page 报错 → 补 refresh()（委托 win.refresh()）。
2. 同步页连接状态文案与"真实接口未接入"断言不一致 → 文案改为「连接状态：{state}（当前仅模拟数据源，真实接口未接入）」，断言同步核对。
3. 群映射测试未显式启用配置导致落入 disabled 分支 → 测试显式 setChecked(True)，排除歧义（非放宽断言）。
4. **窗口无法缩小到 1280 以下**：各页表格 resizeColumnsToContents 撑爆 minimumSizeHint（约 1355px）→ 七个表格统一改 QHeaderView.Interactive + ScrollPerPixel + 固定初始列宽；TopBar 加横向滚动容器；StatusCard 最小宽 150→128；顶栏文案精简（完整信息保留 tooltip）。修复后 1280→1024 缩放实测通过。

## 五、五类标注（任务书 §14 口径）

### 实际运行通过（windows 真实平台）
- 软件启动显示、十页导航切换、最大化/还原、窗口缩放 1280→1024、安全关闭（后台线程停止后窗口隐藏）。
- 11 张页面截图为 windows 平台真实渲染 grab() 采集（docs/ui_screenshots_0.1.6/），目检工作台/同步/核验三页：布局统一、卡片真实统计、Key 掩码、模拟标注、核验安全提示齐全。

### 自动化测试通过（offscreen 驱动真实 PySide6 控件）
- 全量 303 项（含本轮 30 项专项）；首页统计真实性、Key 不进日志、线程/连接不重复、时间筛选、群配置 updated_at、窗口行为与 ui_settings 持久化、核验存活守卫拒绝、单节点规则与发送安全全部回归。

### 模拟环境验证
- 发送链路仍为 MockWeComSender；同步链路仍为 MockTaskAdapter（界面明确标注"模拟同步"）；截图脚本使用临时库+演示数据+假 Key（sk-DEMO-FAKE-KEY-not-real-0000，非真实凭据）。

### 未验证
- 人工桌面交互验收：托盘图标双击/右键菜单实际点击、ask 三选弹窗真实鼠标操作、多显示器/高 DPI 缩放组合、长时间运行稳定性（数小时级）。
- 真实企微登录状态检测（能力不存在，界面固定"未接入"）。

### 尚未实现（界面已占位并明确标注，非测试遗漏）
- 真实企微发送、真实平台 API 对接、授权服务器/激活码/设备绑定/有效期校验、开机启动、检查更新、群名称映射管理、API Key 加密存储、端到端 exactly-once。

## 六、任务书 §9 验收对照

| 验收项 | 结论 | 证据 |
|---|---|---|
| 软件启动正常 | 通过 | windows 冒烟 SMOKE_OK |
| 所有导航页面可切换 | 通过 | NavigationTests + 冒烟十页切换 |
| 最大化/缩放正常 | 通过 | WindowBehaviorTests + 冒烟 1280→1024 |
| 首页数据来自实际数据源或明确标记模拟 | 通过 | DashboardRealDataTests（真实 SQLite 统计随数据变化） |
| 不存在虚假连接成功 | 通过 | ApiKeySafetyTests（ok=False+无"连接成功"） |
| API Key 不明文进普通日志 | 通过 | ApiKeySafetyTests（日志文件+日志表扫描） |
| 页面切换不重复启动后台线程 | 通过 | ThreadAndConnectionTests（对象同一性） |
| 原有任务/日志/执行记录不丢失 | 通过 | 本轮零迁移（沿用 v6）；迁移兼容测试全过 |
| 原有业务测试全部回归 | 通过 | 273 基线零回退，全量 303 OK |
| 不影响单机单节点 wxid 限制 | 通过 | node_rule 44 项全过；节点页走既有安全修改流程 |
| 不绕过发送安全保护 | 通过 | send_safety 54 项全过；ReviewSafetyUiTests 存活拒绝 |
| 无明显卡顿或崩溃 | 通过（自动化+冒烟范围内） | 303 项+冒烟无崩溃；长时间运行未验证（如实标注） |

## 七、交付包原地更新与解压独立复验（真实执行）

- 交付包：D:\TaskPilot\TaskPilot_开发测试版_0.1.6.zip（**原地更新同名包**，含 TP-016 + TP-UI-001 全部已提交文件）。
- 打包口径：git ls-files 已提交文件全量（含新增 ui 组件/页面/测试/文档/11 张截图），顶层同名目录 TaskPilot_开发测试版_0.1.6/。
- **PACK OK：files=104，size=1592207 字节，MD5=8e2bf030de01873e2968d8e3b5f09043**。
- 解压到全新临时目录独立复验：
  - `python -m compileall -q taskpilot tests main.py` → COMPILE_OK。
  - `python -X utf8 -m unittest discover -s tests -v`（offscreen）→ **Ran 303 tests in 67.973s OK**（完整日志留存 /tmp/tp_zip_verify_ui.log）。
  - windows 真实平台冒烟（按 main 入口同样装配：Database→TaskRepository→SettingsService.ensure_app_defaults→MainWindow）→ **ZIP_SMOKE_OK：十页切换正常、安全关闭后窗口隐藏**。
- 复验过程如实记录：冒烟脚本首两次因类名/构造参数笔误失败（Repository→TaskRepository、补 Database 参数），按 app.py 实际装配修正后通过；非交付包缺陷。

## 八、结论

TP-UI-001 界面框架轮达到任务书 §9 全部可在当前环境验证的验收项；版本保持 0.1.6，与 TP-016 同分支同 ZIP 增量交付。**待审核，不认定为正式通过版本，不得提前合并。**