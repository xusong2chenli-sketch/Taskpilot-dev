# 自动化测试报告 · TP-UI-003（TaskPilot 0.1.9）

- 分支：`feature/TP-UI-003-workbench-redesign-r2`；开发起点 `a13a110`（基准 `1a16933`）
- 环境：Windows 11、Python 3.14.6、PySide6；测试平台 `QT_QPA_PLATFORM=offscreen`；`NO_PROXY=127.0.0.1,localhost`
- 原始日志（随 Git/ZIP 交付）：
  - 全量回归：`docs/test_ui003_full_regression.log`（最终轮，布局修复后代码）
  - 专项＋UI 框架：`docs/test_ui003_ui_tests.log`（115 项）

## 一、执行命令

```bash
# 全量回归（最终轮）
QT_QPA_PLATFORM=offscreen NO_PROXY="127.0.0.1,localhost" no_proxy="127.0.0.1,localhost" \
  python -X utf8 -m unittest discover -s tests -p "test_*.py" -v

# 专项＋UI 框架（115 项）
QT_QPA_PLATFORM=offscreen ... python -X utf8 -m unittest -v \
  tests.test_workbench_tp_ui003 tests.test_workbench_ui_tp_ui003 \
  tests.test_ui_framework tests.test_ui_integration_tp002
```

## 二、结果汇总（以实际运行为准）

| 轮次 | 范围 | 总数 | 通过 | 失败 | 错误 | 跳过 | 耗时 | 结论 |
|------|------|------|------|------|------|------|------|------|
| 专项 | 服务 32＋UI 19＋框架 30＋集成 34 | 115 | 115 | 0 | 0 | 0 | 18.557s | OK |
| 全量第 1 轮 | 全部 | 621 | 620 | 1 | 0 | 0 | — | 1 项偶发失败（见 §四） |
| 全量第 2 轮 | 全部 | 621 | 621 | 0 | 0 | 0 | 189.8s | OK |
| 全量第 3 轮（最终，布局修复后） | 全部 | 621 | 621 | 0 | 0 | 0 | 187.866s | OK（退出码 0） |

- 总数构成：570 项存量测试＋32 项工作台服务专项（`tests/test_workbench_tp_ui003.py`）＋19 项工作台 UI 专项（`tests/test_workbench_ui_tp_ui003.py`）＝621。
- 跳过 0：日志中出现的 "skipped" 字样均为测试名称/文案（去重跳过语义），非 unittest 跳过标记；最终结论行为 `OK`（非 `OK (skipped=…)`）。
- 存量测试未删除、未放宽断言；仅 7 处最小适配（见 §五书面豁免清单）。

## 三、新增专项测试清单

### 服务层 32 项（tests/test_workbench_tp_ui003.py）

| 测试类 | 项数 | 覆盖 |
|--------|------|------|
| PlatformClassifyTests | 1 | 去重键前缀→平台归类规则（sxjob: 前缀/无前缀 hnwb/空 manual/未知前缀不猜值） |
| StatsTests | 2 | 空库全 0；今日口径与状态分桶（成功=simulated/completed、失败、待执行=pending/retry_wait、执行中/待核验全库口径） |
| TaskListTests | 5 | 平台筛选、platform 字段附加、关键词＋状态筛选、LIKE 转义（% _ \ 字面匹配）、未知前缀不误归类 |
| DetailLedgerTests | 5 | 任务不存在、无执行记录零进度、执行统计与账簿一致、空消息占位、长消息摘要截断 |
| PlatformStateTests | 5 | 双平台默认未配置且独立、单平台异常不影响另一平台、同步异常标签、**无 API Key 泄露**、已验证状态标签 |
| SystemStateTests | 2 | 六项状态如实（发送引擎/授权=未接入）、节点配置后如实反映 |
| EventTests | 6 | 三来源聚合、级别筛选、来源筛选、模拟文案不冒充真实成功、导出 UTF-8、空事件 |
| ControlBoundaryTests | 6 | 暂停仅限 pending/retry_wait、sending 不可暂停/停止、needs_review 不可打断、终态不复活、暂停→继续恢复 pending、自动同步开关持久化 |

### UI 层 19 项（tests/test_workbench_ui_tp_ui003.py，offscreen 真实控件）

| 测试类 | 项数 | 覆盖（对应任务书 §6/§7） |
|--------|------|------|
| EmptyStateTests | 1 | 空数据四卡 0＋空状态提示 |
| FilterTests | 3 | 关键词/状态/平台筛选控件生效 |
| DetailLedgerTests | 4 | 选中任务联动详情与进度、needs_review 高亮且无快捷重发、双击账簿开条目对话框、双击任务开详情 |
| LogPanelTests | 3 | 级别筛选、导出落盘、清空按钮禁用且注明原因 |
| ControlBarTests | 4 | 按钮随状态边界启停、暂停→继续→停止全流转落库、停止全部跳过在途/待核验、立即同步调真实服务且同步中禁用 |
| RobustnessTests | 4 | 长文本不崩溃、窄窗切换标签页抽屉、刷新异常不崩溃、顶栏双平台 chips 真实状态 |

## 四、失败与偶发说明（不隐去）

- 全量第 1 轮唯一失败：`test_send_safety.NodeChangeConcurrencyTests.test_concurrent_change_node_only_one_wins`（断言 2 != 1，并发换节点竞争窗口计数）。
- 甄别：该测试单独复跑 3 次全部通过（`discover -s tests -p test_send_safety.py -k test_concurrent_change_node_only_one_wins`）；随后全量第 2、3 轮均通过。判定为高负载下线程调度时序偶发，非本次改动引入（本次未触碰节点并发代码路径）。已列入已知问题清单持续观察。
- 注意：单独运行该文件须用 `discover -s tests -p test_send_safety.py -k …`；直接 `unittest tests.test_send_safety` 会因跨文件导入报 ModuleNotFoundError（存量测试组织方式，非缺陷）。

## 五、旧测试调整书面豁免清单（7 处，均保留原断言意图）

| # | 文件:行 | 原断言 | 调整 | 豁免依据 |
|---|---------|--------|------|----------|
| 1 | tests/test_ui_integration_tp002.py:131 | card_all 全库总数卡 | 全库数改由 extra_stats 文本承接，仍对照 repo.workbench_stats 真实值 | §3.3/§11 四卡改今日口径 |
| 2 | tests/test_ui_integration_tp002.py:150 | 四卡=全库口径 | 四卡断言改 today_success/today_failed/today_waiting，逐卡对照 SQLite | 同上 |
| 3 | tests/test_ui_integration_tp002.py:162 | 夹具计划时间为过去/未来 | 夹具改用今日，状态变化→卡片变化断言意图不变 | 同上 |
| 4 | tests/test_ui_integration_tp002.py:532 | 注入 repo 旧统计方法异常 | 改注入 workbench_stats 同一异常，验证不崩溃意图不变 | 统计入口迁移 |
| 5 | tests/test_ui_framework.py:163 | 四卡含待核验计数 | 待核验移入 extra_stats，仍逐卡对照真实统计 | §3.3/§11 |
| 6 | tests/test_ui_framework.py:194 | run_status_label 单标签 | 由系统状态卡＋底部控制栏承接，节点/模拟/未配置断言保留 | §11 六项状态卡 |
| 7 | tests/test_ui_framework.py:362 | 窗口标题含 0.1.8 | 改断言 0.1.9 | 版本收口（config.APP_VERSION） |

代码内均带 `【书面豁免 TP-UI-003】` 注释；历史版本（0.1.4/0.1.5/R1/R2）豁免记录见既有文档，本次未新增改动。

## 六、截图脚本自检

`Temp\tp_ui003_shots.py`（临时脚本，不入库）：16 项运行断言全过（SMOKE_OK），15 张截图全部生成（FAILED_SHOTS=[]）。断言覆盖：播种数据计数、筛选行数、模态弹框出现、窄窗切换/恢复、重启后统计与列表一致。

## 七、结论

最终全量 621 项全部通过（原始日志随包交付）。本报告为开发方自测记录，正式验收以独立审核为准。