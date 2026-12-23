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
