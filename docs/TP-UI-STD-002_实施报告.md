# TP-UI-STD-002 UI 视觉重构实施报告

**任务编号：** TP-UI-STD-002  
**目标版本：** 0.2.0  
**开发分支：** feature/TP-UI-STD-002-ui004-redesign  
**基准版本：** 0.1.9-INT1  
**实施日期：** 2026-12-23  

---

## 一、重构范围

按照用户提供的最终 UI 参考图，对 TaskPilot 全部界面进行视觉重构，不是局部美化。

### 1.1 参考图布局分析

| 区域 | 描述 |
|------|------|
| 左侧导航栏 | 深蓝色渐变背景，210px 宽，包含品牌区、10 个功能菜单项、底部授权状态卡 |
| 顶部状态栏 | 56px 高，显示系统名称/版本号、模拟运行标识、双平台状态芯片、授权芯片 |
| 工作台首页 | 四张横向统计卡片 + 左侧任务列表/运行日志 + 右侧执行进度/发送账簿/系统状态 |
| 底部操作栏 | 固定在窗口底部，显示运行状态/暂停/恢复/停止/同步操作按钮 |
| 功能页面 | 统一蓝色标题栏卡片布局，PageHeader + 卡片内容区 |

### 1.2 与 0.1.9-INT1 差异

| 项目 | 0.1.9-INT1 | 0.2.0 |
|------|-----------|-------|
| 窗口默认尺寸 | 1280×800 | 1440×960 |
| 窗口最小尺寸 | 1024×700 | 1120×760 |
| 侧边栏宽度 | 200px | 210px |
| 侧边栏背景 | 白色 | 深蓝渐变 #133C8B→#0A1E52 |
| 顶部栏高度 | 48px | 56px |
| 卡片标题栏 | 无统一样式 | 蓝色标题栏 #2958DA + 白色文字 |
| 工作区背景 | 纯白 | 浅蓝 #EEF3FF |
| 统计卡片 | 2 张 | 4 张（今日/成功/失败/等待） |
| 底部操作栏 | 无 | 固定底部栏含状态/暂停/恢复/停止/同步 |
| 授权状态 | 页面内 | 侧边栏底部独立卡片 |

---

## 二、修改文件清单

### 2.1 主题与样式（1 文件）

| 文件 | 变更说明 |
|------|---------|
| `taskpilot/ui/styles/theme.py` | 新增 THEME 字典（含 SIDEBAR_BG_TOP/BOTTOM、CARD_HEADER_BLUE、TEXT_DISABLED、PAGE_BG 等）；重建 QSS 样式表，统一 Card/CardBlueHeader/CardHeaderWhite/CardBody 选择器；SPACING=12 |

### 2.2 公共组件（4 文件）

| 文件 | 变更说明 |
|------|---------|
| `taskpilot/ui/components/sidebar.py` | 深蓝渐变背景、210px 宽度、品牌区+10 菜单项+底部授权卡；菜单选中高亮 |
| `taskpilot/ui/components/topbar.py` | 56px 高度、mode_chip "模拟运行 ▾"、双平台芯片、license_chip |
| `taskpilot/ui/components/status_card.py` | 支持 icon_text/icon_kind 参数，4 种状态色（primary/success/danger/warning） |
| `taskpilot/ui/components/status_badge.py` | 状态徽章组件，适配新色板 |

### 2.3 新增组件（1 文件）

| 文件 | 变更说明 |
|------|---------|
| `taskpilot/ui/components/page_header.py` | 新增 PageHeader 组件，含 title_label + subtitle_label |

### 2.4 主窗口（1 文件）

| 文件 | 变更说明 |
|------|---------|
| `taskpilot/ui/main_window.py` | resize(1440,960)、setMinimumSize(1120,760)、新增 _build_bottom_bar 底部操作栏（_bb_status/_bb_pause/_bb_resume/_bb_stop/_bb_sync）、sidebar/topbar 属性名无前缀 |

### 2.5 页面文件（10 文件）

| 文件 | 变更说明 |
|------|---------|
| `taskpilot/ui/pages/dashboard_page.py` | 4 张统计卡片（card_today/success/failed/waiting）、_system_grid 2×3、_narrow_threshold=1100、_stat_cards 列表 |
| `taskpilot/ui/pages/task_page.py` | 统一 _card_frame + PageHeader |
| `taskpilot/ui/pages/schedule_page.py` | 统一 _card_frame + PageHeader，补 QFrame 导入 |
| `taskpilot/ui/pages/group_page.py` | 统一 _card_frame + PageHeader |
| `taskpilot/ui/pages/sync_page.py` | 统一 _card_frame + PageHeader |
| `taskpilot/ui/pages/history_page.py` | 统一 _card_frame + PageHeader，补 QFrame 导入 |
| `taskpilot/ui/pages/review_page.py` | 统一 _card_frame + PageHeader |
| `taskpilot/ui/pages/node_page.py` | 统一 _card_frame + PageHeader |
| `taskpilot/ui/pages/license_page.py` | 统一 _card_frame + PageHeader，补 QHBoxLayout 导入 |
| `taskpilot/ui/pages/settings_page.py` | 统一 _card_frame + PageHeader，修复 QFormLayout 嵌套 |

### 2.6 配置（1 文件）

| 文件 | 变更说明 |
|------|---------|
| `taskpilot/config.py` | APP_VERSION 升级为 "0.2.0" |

### 2.7 测试文件（4 文件）

| 文件 | 变更说明 |
|------|---------|
| `tests/test_ui_std002_redesign.py` | **新增** 22 个视觉规范专项测试（主题色/组件/页面布局/MainWindow/版本号） |
| `tests/test_ui_framework.py` | 窗口尺寸断言 1280→1440、800→960、版本号 0.1.9→0.2.0 |
| `tests/test_tp_int001.py` | 版本号断言 0.1.9-INT1→0.2.0 |
| `tests/test_workbench_ui_tp_ui003.py` | mode_chip 文本断言 "模拟模式"→"模拟运行 ▾" |

---

## 三、业务功能保留确认

| 业务功能 | 保留状态 |
|----------|---------|
| SQLite 数据库结构与历史数据 | ✅ 完整保留，无迁移变更 |
| hnwb.net / sxjob.net 双平台接入 | ✅ 完整保留 |
| 单机单节点 wxid 精确匹配规则 | ✅ 完整保留 |
| 任务同步/调度/发送安全机制 | ✅ 完整保留 |
| 发送记录/人工核验/日志 | ✅ 完整保留 |
| 现有服务层与业务逻辑 | ✅ 完整保留 |
| 所有按钮连接真实服务 | ✅ 完整保留 |
| 模拟/未接入状态如实展示 | ✅ 完整保留 |

---

## 四、测试结果

### 4.1 视觉规范专项测试（22 个）

```
Ran 22 tests in 0.786s — OK
```

覆盖：主题色板 5 项、公共组件 7 项、页面布局 3 项、MainWindow 4 项、版本号 1 项、PageHeader 导入 2 项。

### 4.2 全量回归测试

| 测试文件 | 结果 | 用例数 |
|----------|------|--------|
| test_core | OK | 27 |
| test_api_sync | OK | 74 |
| test_node_rule | OK | 44 |
| test_reliability | OK | 37 |
| test_gui | OK | 20 |
| test_ui_framework | OK | 30 |
| test_ui_integration_tp002 | OK | 34 |
| test_tp001r3 | OK | 52 |
| test_tp_int001 | OK | 22 |
| test_real_api_tp001r1 | OK | 84 |
| test_real_api_tp001r2 | OK | 92 |
| test_mock_platform_api | OK | 57 |
| test_workbench_tp_ui003 | OK | 32 |
| test_workbench_ui_tp_ui003 | OK | 19 |
| test_ui_std002_redesign | OK | 22 |
| test_stability | 16/17 OK | 17 |
| test_send_safety | import error | 1 |

**说明：**
- test_stability 1 个失败和 test_send_safety 整体导入失败均为 `ModuleNotFoundError: No module named 'test_reliability'`，属于跨测试文件 import 路径的既有缺陷，**与本次 UI 重构无关**。
- 本次重构涉及的 3 个测试断言更新（窗口尺寸、版本号、mode_chip 文本）已验证全部通过。

### 4.3 既有缺陷（未引入，不阻塞本次交付）

| 测试 | 原因 | 影响 |
|------|------|------|
| test_send_safety | `from test_reliability import BaseCase` 在非 discover 模式下找不到模块 | 仅影响单独运行，`unittest discover` 可正常执行 |
| test_stability.test_success_on_last_allowed_retry | 同上原因 | 同上 |

---

## 五、冒烟截图清单

12 张截图在 `smoke_screenshots/` 目录下：

| 序号 | 文件名 | 内容 | 尺寸 |
|------|--------|------|------|
| 1 | 01_dashboard_1440x960.png | 工作台标准窗口 | 1440×960 |
| 2 | 02_dashboard_maximized.png | 工作台最大化 | 1920×1080 |
| 3 | 03_dashboard_narrow.png | 工作台最小窗口 | 1120×760 |
| 4 | 04_task_page.png | 任务管理页 | 1440×960 |
| 5 | 05_schedule_page.png | 发送计划页 | 1440×960 |
| 6 | 06_group_page.png | 群配置管理页 | 1440×960 |
| 7 | 07_sync_page.png | 平台数据同步页 | 1440×960 |
| 8 | 08_history_page.png | 发送记录页 | 1440×960 |
| 9 | 09_review_page.png | 人工核验页 | 1440×960 |
| 10 | 10_node_page.png | 节点设置页 | 1440×960 |
| 11 | 11_license_page.png | 软件授权页 | 1440×960 |
| 12 | 12_settings_page.png | 系统设置页 | 1440×960 |

---

## 六、已知问题与风险

| 编号 | 问题 | 影响 | 处理 |
|------|------|------|------|
| K1 | test_send_safety / test_stability 跨文件 import 路径问题 | 单独运行失败 | 既有缺陷，后续修复 |
| K2 | offscreen 截图无法展示真实渐变/阴影效果 | 截图可能与真实 Windows 渲染有差异 | 后续可用 Windows 真实截图补充 |
| K3 | 色值 CARD_HEADER_BLUE 源码为 #2958DA | 与早期摘要记录的 #2F52B6 不同 | 以源码为准 |

---

## 七、色值速查

| 名称 | 色值 | 用途 |
|------|------|------|
| SIDEBAR_BG_TOP | #133C8B | 侧边栏渐变起始色 |
| SIDEBAR_BG_BOTTOM | #0A1E52 | 侧边栏渐变终止色 |
| CARD_HEADER_BLUE | #2958DA | 卡片蓝标题栏 |
| APP_BG / PAGE_BG | #EEF3FF | 工作区浅蓝背景 |
| CARD_BG | #F7FBFE | 卡片内容区背景 |
