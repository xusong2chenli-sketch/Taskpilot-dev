# PR 材料：TP-UI-002 业务页面与 SQLite 数据服务集成（0.1.7）

**状态：审核草稿。未经复审不得合并。**

## 分支与基线

- 源分支：`feature/TP-UI-002-service-integration`
- 创建基线：`1ece6a7ac2fef5e27a5dbd05b2a2e74fd06b1baa`（feature/TP-016-api-sync-foundation 的 TP-UI-001 收口 HEAD，含 TP-016+TP-UI-001，**均未审核**）
- 目标分支：develop（**待审核链**：TP-015/0.1.5.1 → TP-016 → TP-UI-001 → 本轮，建议按序复审）
- main/develop 未动（`6a2b38f26af179822875f8852060b91d252512b2`）；v0.1.4 标签完好；无 force push、无 Tag（每可交付版本附注 Tag 由审核方裁定）
- 远程：GitHub `xusong2chenli-sketch/Taskpilot-dev`

## 本轮提交清单

| Commit | 类型 | 内容 | 规模 |
|---|---|---|---|
| `5482b6883e2004b3108543f04b2876c635c96913` | feat(service) | 版本 0.1.7；同步统计九键持久化（兼容旧四键）；群映射 CRUD+操作记录（上限200）；发送记录外部编号双来源查询 | 4 文件 +128/−18 |
| `6cad774e1c319f9e31108c2fb5f8c0cdb8b25a39` | feat(ui) | 工作台六卡片；任务详情创建时间+双字段搜索；同步页七项统计+防重复（含 busy 分支缺口修复）；群配置 CRUD 界面+操作记录表；记录详情入口+模拟标注；核验防重复；节点变更记录表；统一异常提示 | 9 文件 +462/−93 |
| `1e6570119c65034751ff23d8ce6004e85514937c` | test(ui) | 新增 tests/test_ui_integration_tp002.py 34 项；ui_framework 标题断言 0.1.7 适配（唯一书面豁免） | 2 文件 +630/−1 |
| `64ff912bbdf74ad5accd102293e8add4fa97834c` | docs(ui) | 测试报告/日志全文/文件清单/功能说明/已知问题与对照表/PR材料/11 张截图；README/CHANGELOG/PROJECT_STATE 0.1.7 收口 | 22 文件 +1158/−6 |
| 本提交（docs(test)） | docs(test) | 补记交付包校验值与解压独立复验结果 | 2 文件 |

## 交付包与解压独立复验（真实执行）

- ZIP：`TaskPilot_开发测试版_0.1.7.zip`，**127 文件 / 2,904,952 字节 / MD5 `599191743f4cf5c975af531c3b9a33da`**（含三份原始 .log 原件；.gitignore 排除 *.log 故原件不入 Git、随包交付）。
- 解压独立复验（全新临时目录，与开发仓库隔离）：
  - 全量 `QT_QPA_PLATFORM=offscreen python -X utf8 -m unittest discover -s tests -v` → **Ran 337 tests in 83.804s — OK**。
  - windows 真实平台冒烟 → **SMOKE_OK pages=11**，最大化/还原/缩放/安全关闭 OK，11 张截图正常生成。
- 最终 HEAD 以本补记提交为准（推送后见分支最新提交）。

## 审核要点

1. **零迁移**：SCHEMA_VERSION 保持 6，无 DDL；操作记录/九键统计存既有 app_settings JSON 键，旧配置缺键兜底；v5→v6 升级界面可见历史专项验证（LegacyUpgradeUi）。
2. **发送安全零回退**：send_authorization/review_service/node_service/recovery 服务层**零改动**；UI 核验不绕过存活守卫（专项：存活租约拒绝核验+状态不变+按钮恢复+释放后放行）；send_safety 54 项全过。
3. **单节点规则零回退**：node_rule 44 项全过+专项 3 项（空/NULL/空格/不匹配/未配置全拒）。
4. **测试纪律**：旧 303 项零删除/跳过/放宽，唯一豁免为窗口标题版本断言（0.1.6→0.1.7）；全量 **337 项 OK（87.260s）**，原始日志全文入 docs（.log 原件随 ZIP）。
5. **如实标注**：模拟同步/模拟发送/未接入/开发测试状态全标注；API Key 明文警示保留；**发送安全与 Key 存储问题继续在待处理清单，未标记已解决**；不宣称 exactly-once。
6. **实现缺陷修复记录**：search_send_logs 外部编号搜不到历史（add_send_log 不写该列）→ 双来源匹配修复；手动同步 busy 分支不恢复按钮 → 全路径恢复。测试缺陷（模态桩缺失挂起）如实记录于测试报告第二节。

## 验收对照（任务书 §9）

打开可见真实数据库统计 ✔；任务查询筛选 ✔；同步页改配置+Mock 同步 ✔；群配置管理 ✔；发送记录查看 ✔；核验走既有服务 ✔；节点查看管理 ✔；关闭重开数据保留 ✔（ApiConfigPersist/GroupCrud 重开断言）。逐按钮真实业务、未实现明确标注 ✔。