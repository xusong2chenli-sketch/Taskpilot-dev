# TaskPilot 正式版 UI 设计规范（TP-UI-001）

> 本文档为 TaskPilot 后续所有版本的**长期界面设计基准**。后续版本新增模块必须遵循本规范，不允许每个模块自行设计一套窗口风格。
> 适用版本：0.1.6（TP-UI-001 与 TP-016 同版本增量交付）。技术框架：Python + PySide6。
> 原则：先统一框架，再逐步接入业务；不为界面效果重写已完成的业务逻辑，不破坏数据库与发送安全机制。

## 一、整体风格

- 浅色商务风格，现代企业级管理软件视觉（参考 Windows 11 / 现代 SaaS 管理后台）。
- 简洁、清晰、专业；不使用过多渐变、阴影和装饰。
- 兼容 Windows 10 / Windows 11 常见分辨率；默认窗口 **1280 × 800**，支持最大化、最小化、关闭、尺寸调整。
- 布局：**左侧导航栏 + 顶部状态栏 + 中央内容工作区**；全部使用布局管理器，不使用固定坐标堆砌。

## 二、色彩与字体（唯一来源：taskpilot/ui/styles/theme.py）

| 用途 | 常量 | 色值 |
|---|---|---|
| 主色（主按钮/选中导航/进行中状态） | PRIMARY | #2878C8 |
| 主色深（悬停/按下） | PRIMARY_DARK | #1E5FA0 |
| 主色浅（选中背景/信息提示底） | PRIMARY_LIGHT | #E8F1FB |
| 页面背景 | BG | #F5F7FA |
| 工作区/卡片背景 | WORKSPACE | #FFFFFF |
| 边框 | BORDER | #E3E8EF |
| 主文字 | TEXT | #2B3440 |
| 次要文字 | TEXT_SECONDARY | #6B7683 |
| 成功 | SUCCESS | #2E9E5B |
| 等待/警告 | WARNING | #D98A00 |
| 失败/危险 | DANGER | #D64545 |
| 普通/中性 | NEUTRAL | 灰色系 |

- 字体：Microsoft YaHei UI（Windows 中文环境默认）；页面标题、卡片数值、正文分级字号在 theme.py 统一定义。
- 尺寸常量：圆角 RADIUS=6；按钮高度 BUTTON_HEIGHT=32；输入框高度 INPUT_HEIGHT=30；表格行高 TABLE_ROW_HEIGHT=30；内容间距 SPACING=12；侧边导航宽 200。
- **新增页面/组件不得私自定义颜色与尺寸**，一律引用 theme.py 常量与 build_qss() 生成的统一样式。

## 三、按钮与状态标签

- 主按钮：蓝色（PRIMARY）；次按钮：浅灰（objectName btnKind=secondary）；危险按钮：红色（btnKind=danger）。
- 状态标签（components/status_badge.py，STATUS_KIND 统一映射）：
  - 成功绿：simulated、completed
  - 等待橙：pending、retry_wait、needs_review
  - 进行中蓝：sending
  - 失败红：failed
  - 普通灰：paused、stopped、cancelled
- STATUS_LABELS（10 个本地状态中文名）**唯一定义处为 components/status_badge.py**；main_window 以同名导入保持兼容，禁止第二份定义。

## 四、左侧导航（固定结构，components/sidebar.py NAV_STRUCTURE）

```
工作台
  ⌂ 工作台（dashboard，默认页）
任务中心
  ☰ 任务管理（tasks）
  ◷ 发送计划（schedule）
  ⊞ 群配置管理（groups）
数据中心
  ⇅ 平台数据同步（sync）
  ≣ 发送记录（history）
  ✓ 人工核验（review）
系统管理
  ◉ 节点设置（node）
  ✦ 软件授权（license）
  ⚙ 系统设置（settings）
```

- 菜单含图标、文字、选中状态（checkable + navItem 属性样式）；分组标题 NavSection。
- 后续新增功能必须挂入本导航结构（新增分组或组内条目），不得另开独立风格窗口。

## 五、顶部状态栏（components/topbar.py）

展示：软件名与版本号、系统运行状态（标注"模拟发送"）、节点状态与 wxid、外部平台同步状态（开关/间隔/最近同步时间）、企微登录状态（**固定"未接入"，待真实检测功能完成后才可展示真实状态**）、最小化到托盘入口。

- 窄窗口下顶栏置于横向滚动容器（TopBarScroll），不撑爆窗口最小宽度。
- 状态数据由 MainWindow._refresh_topbar() 统一刷新，页面不得各自维护一套状态文案。

## 六、页面清单与数据纪律（pages/ 十页）

| 页面 | 文件 | 数据来源 | 本阶段状态 |
|---|---|---|---|
| 工作台 | dashboard_page.py | repo.dashboard_stats()/recent_tasks()、节点/同步服务（**真实 SQLite 统计**） | 已实现 |
| 任务管理 | task_page.py | TaskService.search + 时间区间筛选；详情 TaskDetailDialog | 已实现 |
| 发送计划 | schedule_page.py | repo.list_all() 过滤计划状态，只读展示 | 已实现（只读） |
| 群配置管理 | group_page.py | TaskGroupService（外部群名/本机群名分开保存，updated_at 记录） | 已实现（配置级） |
| 平台数据同步 | sync_page.py | ApiConfigService + SyncService（Key 密码形式+掩码；**模拟同步标注**） | 已实现（模拟数据源） |
| 发送记录 | history_page.py | repo.search_send_logs()（关键词+结果筛选） | 已实现 |
| 人工核验 | review_page.py | ReviewService（**存活守卫拒绝路径原样保留**） | 已实现 |
| 节点设置 | node_page.py | NodeService（单节点，修改走既有安全流程） | 已实现 |
| 软件授权 | license_page.py | 无（全部禁用+开发测试状态标注） | 占位（未实现） |
| 系统设置 | settings_page.py | ui_settings 键持久化；日志查看/数据库状态真实读取；开机启动/检查更新禁用+说明 | 部分实现 |

**数据纪律（强制）**：
1. 首页卡片与列表必须来自 SQLite 或真实业务状态，禁止虚假固定数据。
2. 未实现功能一律显示"未接入 / 暂不可用 / 开发测试状态 / 模拟"，不得包装成已实现。
3. 不存在虚假"连接成功"：测试连接永远明确提示尚未配置真实接口。
4. API Key 密码形式输入、保存后掩码 `****（已配置，长度 n）`，绝不进入普通日志/异常输出/界面明文/Git。
5. 外部群名与本机企微群名分开保存；无确认映射不得视为相同（unmapped 明确提示）。
6. 人工核验不得绕过发送安全：心跳超时≠原发送线程已停止；执行者存活时核验操作被安全拒绝。

## 七、统一反馈组件（components/feedback.py）

- hint(text, kind)：信息/警告/错误三档提示条（HintInfo/HintWarn/HintError）。
- empty_label()：统一空数据提示（EmptyState）；sync_table_empty() 表格空态切换。
- loading_label()：统一加载状态（LoadingState）。
- 所有页面必须具备：空数据提示、错误提示、操作反馈；耗时操作走后台线程并给出状态文案。

## 八、技术约束（强制）

1. 统一 MainWindow 壳：Sidebar + TopBar + QStackedWidget（十页一次创建，switch_page 只切换与刷新）。
2. **页面共享同一 Repository 实例**；数据库访问为每次独立短连接事务，页面切换不重复创建连接、不重复启动后台线程（专项测试以对象同一性断言）。
3. UI 不直接执行耗时网络请求；同步/调度沿用既有 BackgroundRunner(QThread) 双 runner，互斥防重复。
4. 关闭流程沿用既有超时保护（等待后台安全停止，绝不 terminate）；托盘分支只在安全关闭流程之前处理隐藏，不改变收尾逻辑。
5. 窗口行为持久化：app_settings 键 `ui_settings`（JSON：minimize_to_tray/close_action），默认 close_action="exit"（兼容既有自动化测试与保守预期）；可选 ask（三选弹窗）/tray（最小化到托盘）。
6. 系统托盘：QSystemTrayIcon（蓝底白 T 图标），双击/单击恢复窗口，右键菜单"显示主窗口/退出"；退出走原安全关闭流程。托盘不可用时回退普通最小化。
7. 表格统一 QHeaderView.Interactive + 按像素滚动 + 固定初始列宽，禁止 resizeColumnsToContents 撑爆窗口最小尺寸。
8. 不破坏现有 SQLite 结构（本轮零迁移，沿用 v6）与业务服务接口；旧对话框类保留在 main_window.py 供既有入口与测试使用。

## 九、扩展规则（后续版本）

- 新页面：pages/ 下新建模块，实现 refresh()，挂入 NAV_STRUCTURE 与 MainWindow.pages；复用 theme/feedback/status_badge/status_card。
- 新状态：先扩 STATUS_LABELS/STATUS_KIND（唯一处），再落业务。
- 新配置：沿用 app_settings JSON 键模式，提供 load/save 与默认值回退。
- 真实能力接入（企微登录检测/授权/真实 API）后，方可把对应"未接入/模拟"标注替换为真实状态；替换必须伴随真实验证记录。

## 十、截图存档

docs/ui_screenshots_0.1.6/：01_工作台 ~ 10_系统设置 共十页 + 11_最大化_工作台（windows 真实平台 grab() 采集，1280×800 逻辑尺寸 @125% DPI，物理 1600×1000）。