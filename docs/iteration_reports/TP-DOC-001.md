# TP-DOC-001 文档治理实施报告

## 1. 基本信息

- 任务：TP-DOC-001
- 目标：建立低 Token、可追溯的项目文档与迭代管理机制
- 基准产品分支：`feature/TP-UI-STD-002-ui004-redesign`
- 基准 Commit：`4198e25be2d72ab07933b90451a7627fdc12e826`
- 实施分支：`feature/TP-DOC-001-iteration-governance`
- 最近一次状态更新 Commit：`78ddf6c1c0984669ee1bdd3b9526a5d08089a332`
- 实施日期：2026-12-23（Asia/Shanghai）
- 范围：仅文档治理；未修改产品源码、数据库、测试代码或业务功能。

## 2. 本轮发现

仓库已有根目录 `TASKPILOT_PROJECT_STATE.md`，内容包含大量历史实施详情，但开头的当前版本/分支状态明显滞后，且文档体量较大。若再简单新建一份同职责文件，会形成多个状态入口。

本轮决定：
- 新增 `docs/PROJECT_STATUS.md` 作为唯一、精简的当前状态入口；
- 现有 `TASKPILOT_PROJECT_STATE.md` 暂时完整保留，定位为历史归档，不再作为每轮首读文件；
- 新增追加式迭代台账，避免把历史细节全部塞入当前状态文件。

## 3. 新增/更新文件

| 文件 | 变更 |
|---|---|
| `docs/PROJECT_STATUS.md` | 新增唯一当前状态入口，记录0.2.0审核状态、固定产品规则、待办和文档索引 |
| `docs/ITERATION_LOG.md` | 新增迭代台账，整理TP-015至TP-UI-STD-002历史摘要，追加TP-DOC-001 |
| `docs/ITERATION_REPORT_TEMPLATE.md` | 新增统一详细报告模板，明确测试证据、交付物、功能状态和独立审核区 |
| `docs/iteration_reports/README.md` | 新增详细报告归档规则 |
| `docs/development_tasks/TP-DOC-001-文档治理.md` | 新增本次文档治理任务书与验收项 |
| `docs/AI_DEVELOPMENT_RULES.md` | 从1.0更新至1.1，强制最小读取集和每轮文档收口 |
| `docs/development_tasks/开发协作约定.md` | 与新制度保持一致 |

## 4. 设计后的每轮最小读取集

千问每轮开始默认只读取：
1. `docs/PROJECT_STATUS.md`
2. `docs/AI_DEVELOPMENT_RULES.md`
3. 当前任务书

只有任务确实涉及历史缺陷、UI规范、API、安全设计或某次测试证据时，才读取对应历史条目/报告/日志，不再默认通读所有历史文件。

## 5. 迭代收口制度

- 每轮一份详细报告：`docs/iteration_reports/TP-XXX.md`；
- 每轮向 `docs/ITERATION_LOG.md` 追加摘要，禁止覆盖历史；
- 每轮更新 `docs/PROJECT_STATUS.md` 当前状态；
- 开发者自检与独立审核分开记录；
- 测试、截图、ZIP、SHA256 必须真实可验证；
- 旧报告更正通过追加更正记录，不直接改写历史结论；
- 密钥、密码、Token 和个人敏感数据不得进入 Git 文档或证据。

## 6. 测试与验证

- 本轮没有修改产品代码，不适用产品功能回归测试。
- 已通过 GitHub 文件提交接口创建/更新上述 Markdown 文件。
- 分支创建于基准 Commit `4198e25be2d72ab07933b90451a7627fdc12e826`，未改 main/develop。
- 本报告记录的提交均为实际返回的 GitHub Commit SHA；最终分支 HEAD 以远程分支查询结果为准。
- 文档链接、路径和状态仍需独立复核；本报告不将“文件已提交”夸大为“文档治理已验收”。

## 7. 已知限制

1. 旧 `TASKPILOT_PROJECT_STATE.md` 仍保留其历史原文；顶部未插入归档提示，避免在未完整读取/重写全文的情况下覆盖历史文件。新制度和状态入口已明确其归档定位。
2. 既有历史详细报告尚未批量搬迁到 `docs/iteration_reports/`；不做重复复制，旧位置由台账索引。新迭代从本轮开始统一放入新目录。
3. 当前项目状态文件中记录的分支 SHA 是文档更新时已知值；下一轮开始仍须重新查询远程 HEAD。

## 8. 开发者自检

文档结构已建立并提交。待独立审核检查文件是否存在、相对链接是否正确、历史摘要是否准确、状态是否与远程一致。

## 9. 独立审核

- 审核者填写：
- 审核 Commit：
- 结论：待审核
- 是否允许作为 TP-UI-006 基线：待审核
- 遗留问题：待审核
