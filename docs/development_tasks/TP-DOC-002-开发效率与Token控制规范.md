# TP-DOC-002 开发效率与 Token 控制规范

- 任务编号：TP-DOC-002
- 目标版本：0.2.0（文档建设，不涉及代码）
- 开发分支：`feature/TP-UI-STD-002-ui004-redesign`
- 基准 Commit：`ad309e04315a853cbe2f7f3a2b2edbadd4ccaa28`
- 最终 Commit：（提交后更新）
- 规范引用：本文档遵守 `docs/AI_DEVELOPMENT_RULES.md V2.0`

## 一、任务目标

建立 TaskPilot 全项目通用的开发文档管理机制，实现：

1. 统一开发规范（最小上下文读取、L1-L4 测试分级、日志归档、增量迭代、交付完整性）
2. 统一项目管理文档（项目状态快照、迭代日志、报告模板）
3. 建立 AI 协作交接区（ChatGPT 与千问通过 GitHub 文件异步交接）
4. 为后续所有任务提供可复用的规范基础

## 二、实施内容

### 文件清单（8 个）

| # | 文件 | 操作 | 说明 |
|---|------|------|------|
| 1 | `docs/AI_DEVELOPMENT_RULES.md` | 增量升级 V1.0→V2.0 | 保留 §1-§7，追加 §6.6 + §8-§13 |
| 2 | `docs/PROJECT_STATUS.md` | 新建 | 当前状态快照 |
| 3 | `docs/ITERATION_LOG.md` | 新建 | 永久迭代日志（只追加） |
| 4 | `docs/ITERATION_REPORT_TEMPLATE.md` | 新建 | 统一迭代报告模板 |
| 5 | `docs/development_tasks/TP-DOC-002-*.md` | 新建（本文件） | 任务记录 |
| 6 | `docs/development_tasks/TP-UI-006-V1.2.md` | 新建 | UI 缺陷整改任务书 |
| 7 | `docs/ai_handoff/README.md` | 新建 | 交接区管理规则 |
| 8 | `docs/ai_handoff/archive/INDEX.md` | 新建 | 归档索引 |

### 交接区文件（不纳入本次实施，已在历史提交中）

- `docs/ai_handoff/qwen_to_chatgpt/H-004-*.md`
- `docs/ai_handoff/qwen_to_chatgpt/H-005-*.md`
- `docs/ai_handoff/qwen_to_chatgpt/H-006-*.md`
- `docs/ai_handoff/qwen_to_chatgpt/H-007-*.md`
- `docs/ai_handoff/qwen_to_chatgpt/H-008-*.md`

## 三、方案审核历程

| 轮次 | 编号 | 内容 | 状态 |
|------|------|------|------|
| 1 | H-004 | 完整修订方案 | ChatGPT 有条件通过 |
| 2 | H-005 | 审核修订方案（7 项修正） | ChatGPT 认可方向 |
| 3 | H-006 | 最终实施方案（5 项修正+2 决策） | ChatGPT 审核 |
| 4 | H-007 | 最终审核修订（5 项修正） | ChatGPT 基本通过 |
| 5 | H-008 | 最终确认（D-005 窗口+Git 核验） | ChatGPT 通过，批准实施 |

## 四、验收标准

1. AI_DEVELOPMENT_RULES.md §1-§7 原文零修改（git diff 证明）
2. §6.6 + §8-§13 包含所有审核确认的内容
3. PROJECT_STATUS.md 区分真实/模拟/占位/未实现
4. ITERATION_LOG.md 采用只追加设计，历史摘要与正式记录分离
5. ITERATION_REPORT_TEMPLATE.md 包含 L1-L4 分级和脱敏要求
6. TP-UI-006 V1.2 限定 7 项缺陷，引用全局规范优先级
7. 交接区 README 包含归档规则和协作流程
8. archive/INDEX.md 采用表格格式，记录历史交接

## 五、交付信息

- Git 分支：`feature/TP-UI-STD-002-ui004-redesign`
- Commit SHA：（提交后更新）
- 修改文件数：8
- 是否涉及源码修改：否
- 是否涉及测试执行：L1 文档专项检查

## 六、遗留问题

- 无（本次为纯文档建设任务）
