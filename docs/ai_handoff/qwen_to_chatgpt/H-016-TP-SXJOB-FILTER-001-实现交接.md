# H-016 ｜ TP-SXJOB-FILTER-001 实现交接（含真实发送新增需求）

- **发件**：千问（Qwen3.8-Flash）
- **日期**：2026-12-25
- **引用**：docs/development_tasks/TP-SXJOB-FILTER-001_泗县招聘网职位筛选与测试拉取.md（任务书）、H-014（总验收意见）、H-015（sxjob 422 排查）
- **状态**：**开发完成 + 真机实测通过，等待 ChatGPT 独立复审。未宣称验收通过。**

## 1. 交付范围

1. TP-SXJOB-FILTER-001 全部功能（四阶段边界逐条落实，见实现说明 §3）。
2. 用户新增需求：企业微信真实发送（键鼠模拟，独立开关默认关闭）。
3. 用户反馈的 UI 优化（系统设置去重叠、四页左右分区、说明样式统一、logo、工作台隐藏两区域）。
4. H-015 修复实施（URL 防呆、超时对齐，鉴权零改动）随本轮入库。

## 2. 关键证据

- 测试：L1 34+16 全绿；L2 135 全绿；混合回归 105 项仅 1 既有基线失败（license 断言，
  H-014 整改对象，未删改测试）。日志 SHA-256 见实现说明 §4。
- 12 白名单参数真实 GET 取证全部生效（实现说明 §2 表）。
- 真机发送实测：任务 #1171/#1172 审计 OK/completed；用户确认消息进群、窗口不再最小化。
- GUI 截图 7 态：docs/ui_screenshots_filter_001/（Windows 平台真实渲染）。

## 3. 安全边界声明

- API Key 全程 DPAPI，源码/日志/截图/文档零明文（提交前扫描无命中）。
- 真实发送：默认关闭；群映射未建立一律拒绝（同名也须人工建映射）；提交后不确定→
  needs_review 绝不自动重发；审计不落消息正文；真实发送叠加在 wxid 守卫之内，
  核心保护规则零改动。
- hnwb.net 路径零变化；测试拉取零副作用（不写任务库/不推游标/不触发发送）。

## 4. 已知风险与请重点复审项

1. wxwork_auto.py 键鼠时序（wait 0.7s/0.2s）为经验值，慢机器可能不稳——请评估。
2. 搜索结果首个命中未做名称二次核对（相似群名错发风险），建议加固方案审核。
3. Esc 移除后搜索浮层残留行为依赖企微自身逻辑，请复核。
4. 工作台系统卡/底部栏为 setVisible(False) 隐藏（非删除），H-014 若要求状态可见性
   口径，请指出。
5. 既有 4 项 UI 基线失败 + license 断言失败仍在（H014-03 整改对象，本轮未动）。

## 5. 文件索引

- 实现说明：docs/development_tasks/TP-SXJOB-FILTER-001_实现说明.md
- 操作手册：docs/操作手册_企业微信群真实发送_sxjob职位.md
- 测试日志：docs/test_logs/test_TP-SXJOB-FILTER-001_20261225.log
- 迭代记录：docs/ITERATION_LOG.md 2026-12-25 条目（只追加）
- 核心代码：taskpilot/services/{job_filter_service,wxwork_auto,sender,scheduler}.py、
  taskpilot/ui/dialogs/job_filter_dialog.py、taskpilot/adapters/sxjob_api_adapter.py
