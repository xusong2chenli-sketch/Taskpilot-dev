# TP-SXJOB-FILTER-001 实现说明 —— 泗县招聘网职位筛选与测试拉取

- **任务编号**：TP-SXJOB-FILTER-001
- **分支**：feature/TP-UI-STD-002-ui004-redesign
- **日期**：2026-12-25
- **状态**：本地开发完成 + GUI 实测通过，**待 ChatGPT 独立复审**（未宣称验收通过）

## 1. 功能概述

在「平台数据同步」页新增 **sxjob 职位筛选工作台**（JobFilterDialog）：配置筛选条件 →
测试拉取（真实只读 GET）→ 用户确认后导入正式任务库 → 分配企业微信群 → 真实发送为
独立开关（本任务默认关闭，见 §5 四阶段边界）。

- 服务层：`taskpilot/services/job_filter_service.py`（480 行）——条件模型、白名单参数
  映射、服务端/本地筛选边界、分页拉取、企业去重、FilterResult 结构化结果。
- 适配层：`taskpilot/adapters/sxjob_api_adapter.py` 扩展（复用 SxjobReadonlyClient，
  `SXJOB_QUERY_WHITELIST` 12 参数白名单，未声明参数拒绝拼接）；含 H-015 修复
  （`_normalize_base_url` 防呆剥回根地址、超时 10→15s，鉴权逻辑零改动）。
- UI 层：`taskpilot/ui/dialogs/job_filter_dialog.py`（545 行）+ `sync_page.py` 入口。
- 持久化：`app_settings.sxjob_filter_config` 单键 JSON（migrations 幂等补播，零 DDL、
  不升 SCHEMA_VERSION）；保存条件 ≠ 导入。

## 2. 服务端参数真实取证（2026-12-25）

方式：`GET /openapi/job/list?limit=1&offset=0&{param}`，Key 走 DPAPI 内存，无明文落盘
（脚本 tmp/sxjob_param_probe.py）。基线 total=1157。

| 参数 | 探测值 | total | 判定 |
|---|---|---|---|
| keyword | 会计 | 24 | FILTERED 生效 |
| company_id | 1 | 3 | FILTERED 生效 |
| subarea_id | 1 | 0 | FILTERED 生效（该值无数据） |
| category_id | 1 | 0 | FILTERED 生效（该值无数据） |
| is_validated | 1 | 1138 | FILTERED 生效 |
| salary_low | 3000 | 1087 | FILTERED 生效 |
| salary_high | 20000→4000 | 1157→889 | 生效（首轮值过宽） |
| edu | 1 | 22 | FILTERED 生效 |
| region | 1 | 0 | FILTERED 生效（该值无数据） |
| work_years | 1 | 29 | FILTERED 生效 |
| created_start | 2026-12-01 | 124 | FILTERED 生效 |
| created_end | 2026-12-31→12-10 | 1157→1085 | 生效（首轮值过宽） |

结论：白名单 12 参数平台全部接受且真实生效，无一被拒；UI 文案为已取证口径。

## 3. 四阶段业务边界（任务书原则逐条落实）

1. **筛选**：测试拉取只读——不写任务库、不推进同步游标、不触发企业微信（代码级隔离：
   测试拉取走独立 `preview_fetch`，与导入路径无共享写操作）。
2. **导入**：必须用户点击导入并确认；平台命名空间 `sxjob:{id}` 幂等去重；导入后默认
   待配置、暂停状态。
3. **群分配**：群配置管理页映射（外部群名→实际企微群名），未建立映射一律拒绝发送
   （含外部名与实际名相同也必须人工建映射，绝不自动等同）。
4. **真实发送**：独立开关 `real_send_enabled`（默认关闭），属本任务书之外的用户新增
   需求，见 §6。

## 4. 测试

- L1 专项：`tests/test_tp_sxjob_filter_001.py` **34/34 OK**（UI 用例 QT_TEST_UI=1）。
- L1 专项：`tests/test_tp_realsend_001.py` **16/16 OK**。
- L2 回归：send_safety+node_rule+reliability **135/135 OK**；int001+ui_framework+
  workbench+filter 105 项仅 1 项既有基线失败（test_system_states_truthful license 断言
  "未接入" vs "占位模式…"，H-014 整改对象，非本次引入）。
- 测试日志：`docs/test_logs/test_TP-SXJOB-FILTER-001_20261225.md`（12KB，
  SHA-256 `d0a912061ef7ddad065518f7adb3bf12f22caf7b53c171a7b4f7cb351b1ac8a6`）。
- GUI 真实运行截图（7 态，Windows 平台真实渲染）：
  `docs/ui_screenshots_filter_001/01_空态.png ~ 07_已取消.png`。

## 5. 安全与约束遵守

- API Key 仅 DPAPI 加密存储、内存解密使用；源码/日志/截图/文档零明文（提交前扫描无命中）。
- 仅真实只读 GET；hnwb.net 代码路径零改动；wxid 精确匹配/发送守卫/一码一机未破坏
  （真实发送叠加在 GuardedSender 之内）。
- 未删/未跳过任何测试。

## 6. 附带交付：企业微信真实发送（用户新增需求，同轮实测）

- `taskpilot/services/wxwork_auto.py`（290 行）：ctypes Win32 键鼠模拟（find_wecom→激活→
  Ctrl+F→剪贴板粘群名→Enter 开会话→重新激活→前台校验→粘正文→Enter），审计 CSV 不落
  消息正文；64 位句柄类型全声明+剪贴板读回校验（修复假成功）；不发 Esc（修复企微最小化）。
- RoutingSender 按开关路由 Mock/AutoWeCom；未映射拒绝；提交后不确定→needs_review 绝不
  自动重发。
- **真机实测通过**：任务 #1171/#1172 发送成功（审计 OK 已提交/completed，用户确认消息
  进群且窗口不再最小化）。
- 操作手册：`docs/操作手册_企业微信群真实发送_sxjob职位.md`。

## 7. 已知问题与未实现

- subarea_id/category_id/region 无公开字典接口 → 需手填 ID（UI 已标注）。
- expired_status_code 参数禁用（平台行为未证实）。
- 搜索结果首个命中名称未做二次核对（A/B 相似群名存在错发风险，建议后续加固）。
- 测试拉取命中 1155 条时按上限截断，全量分页留后续。
- 既有 4 项 UI 基线失败 + license 断言失败，属 H-014 整改对象。

## 8. 修改文件清单

新增：job_filter_service.py、job_filter_dialog.py（+dialogs/__init__.py）、
wxwork_auto.py、test_tp_sxjob_filter_001.py、test_tp_realsend_001.py、
docs/操作手册_企业微信群真实发送_sxjob职位.md、本说明、测试日志、截图目录。
修改：sxjob_api_adapter.py、scheduler.py、sender.py、settings_service.py、
config_service.py、api_config_service.py、workbench_service.py、migrations.py、
config.py（resource_path）、main_window.py、dashboard_page.py、sync_page.py、
settings_page.py、group_page.py、history_page.py、review_page.py、node_page.py、
license_page.py、sidebar.py、topbar.py、TaskPilot_0.2.1.spec（assets/icon）、
test_tp001r3.py、test_tp_int001.py、docs/PROJECT_STATUS.md、docs/ITERATION_LOG.md。
