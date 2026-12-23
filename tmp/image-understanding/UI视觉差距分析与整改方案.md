# TaskPilot UI 视觉差距分析与整改方案

> 分析日期：2026-12-23
> 基准分支：feature/TP-UI-STD-002-ui004-redesign
> HEAD：1c3ab544330e5bbdb987dd6d666bac8153eab30a

---

## 一、参考图 vs 当前实现 — 7 项核心差距

### 1. 左侧导航栏
- **参考图**：深蓝色藏青背景（接近 #0A1E52~#133C8B 渐变），与右侧白色内容区强烈对比；较窄紧凑
- **当前实现**：QSS 已有 `qlineargradient(stop:0 #133C8B, stop:1 #0A1E52)`，但 **固定宽度 210px 偏宽**，导致主内容区被压缩
- **差距原因**：侧栏宽度 `setFixedWidth(210)` 过大；选中项样式基本正确但整体偏宽

### 2. 顶部栏
- **参考图**：Logo+节点连接状态(绿色指示灯)+平台状态+模拟运行按钮+时间，元素紧凑
- **当前实现**：胶囊标签独立排列，高度偏高，视觉松散
- **差距原因**：TopBar 组件内各 Chip 间距过大，高度未压缩

### 3. 四张统计卡
- **参考图**：图标位于卡片**左侧**，圆角**正方形色块**包裹白色符号；数字巨大加粗
- **当前实现**：图标位于**左上角**，**圆形纯色底**；数字较小；多了灰色口径说明小字
- **差距原因**：StatusCard 组件的图标布局和形状不对；数字字号偏小

### 4. 左右分栏比例
- **参考图**：约 6:4 或 5:5
- **当前实现**：因导航栏过宽 + `setSizes([620, 420])` 实际偏 6:4 但因侧栏占用导致主区域更窄
- **差距原因**：侧栏 210px 太宽，压缩了主内容区

### 5. 右列进度数字
- **参考图**："284 / 288" 非常醒目，字号极大粗体
- **当前实现**：已用 BigFraction objectName，但实际字号不够大（需确认 QSS 中的 font-size）
- **差距原因**：QSS 中 BigFraction 的 font-size 需要加大到 36px+

### 6. 底部操作栏
- **参考图**：固定悬浮操作条，白色背景+顶部边框线，含暂停/停止/同步大按钮
- **当前实现**：底部控制栏存在但可能视觉上不够突出
- **差距原因**：需要确认是否有明显的顶部阴影/边框分隔

### 7. 整体配色与质感
- **参考图**：现代 SaaS 风格，高饱和度宝蓝主色；卡片有明显投影（box-shadow）；层级分明
- **当前实现**：整体偏灰白，蓝色偏淡；卡片扁平化过度缺乏阴影
- **差距原因**：Card QSS 缺少 box-shadow；整体配色饱和度不够

---

## 二、整改方案（按优先级排序）

### P1：侧栏宽度收窄（影响全局布局）
**文件**：`taskpilot/ui/components/sidebar.py`
**修改**：`setFixedWidth(210)` → `setFixedWidth(180)`
**预期效果**：释放 30px 给主内容区，对齐参考图比例

### P2：统计卡图标改为圆角正方形+左侧布局
**文件**：`taskpilot/ui/components/status_card.py`（或 dashboard_page.py 中的 StatusCard 类）
**修改**：
- 图标从圆形改为圆角正方形（border-radius: 8px 而非 50%）
- 图标位置从左上角改为左侧水平排列
- 移除口径说明小字
- 加大数字字号
**预期效果**：对齐参考图的四张横向统计卡样式

### P3：卡片增加投影
**文件**：`taskpilot/ui/styles/theme.py` — Card QSS
**修改**：为 `QFrame#Card` 添加 `box-shadow` 效果（Qt 中用 `border`+`background` 模拟，或使用 `QGraphicsDropShadowEffect`）
**预期效果**：卡片层级分明，告别扁平线框图风格

### P4：进度数字加大
**文件**：`taskpilot/ui/styles/theme.py` — BigFraction QSS
**修改**：font-size 从当前值加到 36px，font-weight: 800
**预期效果**：执行进度数字醒目，对齐参考图

### P5：顶部栏紧凑化
**文件**：`taskpilot/ui/components/topbar.py`
**修改**：减小 Chip 间距，压缩整体高度
**预期效果**：顶部栏对齐参考图的紧凑排列

### P6：底部操作栏增强
**文件**：`taskpilot/ui/pages/dashboard_page.py` — _build_control_bar
**修改**：增加顶部 border/shadow 分隔线；按钮加大
**预期效果**：底部操作栏视觉上更突出

### P7：配色饱和度提升
**文件**：`taskpilot/ui/styles/theme.py`
**修改**：
- APP_BG 从 `#EEF3FF` 调整为更饱和的浅蓝
- 按钮/链接 PRIMARY 保持 `#1E6AFE`（已足够饱和）
- 确保文字颜色使用 `#1B2A4A`（深蓝黑）而非灰色
**预期效果**：整体色彩更鲜艳，告别灰白感

---

## 三、当前代码关键位置（供开发时直接定位）

### sidebar.py
- L33: `self.setFixedWidth(210)` — 侧栏宽度
- L38-43: 品牌区和 slogan

### theme.py
- L10-16: 侧栏色值常量
- L32: `APP_BG = "#EEF3FF"` — 全局底色
- L131-147: Sidebar QSS
- L158-181: TopBar QSS
- L183+: Card QSS（需确认）

### dashboard_page.py
- L117-131: 四张统计卡构建
- L136-157: 主内容区左右分栏
- L182-183: 底部控制栏
- L260-320: 进度卡构建
- L395-435: 系统状态六宫格
- L437-477: 底部控制栏详细构建

### topbar.py
- 需要读取确认 Chip 间距和高度设置

### status_card.py（或内联在 dashboard_page.py）
- 需要读取确认图标形状和布局方式

---

## 四、实施约束

1. 只修改 UI 层代码，不动业务逻辑
2. 保留所有现有功能和安全守卫
3. 修改后运行 717 项全量测试确保无回归
4. 每项修复单独 commit
5. 修改完成后重新截取真实运行截图
6. 构建新版 ZIP 交付
