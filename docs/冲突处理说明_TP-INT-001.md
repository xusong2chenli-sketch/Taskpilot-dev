# 合并冲突处理说明 — TP-INT-001（R3 合入 UI-003 集成基线）

- 任务书：`docs/development_tasks/TP-INT-001.md` §1.3「merge commit，保留两条历史；冲突逐项分析，禁止用整目录覆盖解决冲突」
- 合并方式：`git merge --no-ff feature/TP-API-001-R3-hardening`（在 `feature/TP-INT-001-r3-ui003-integration` 上）
- 合并提交：`796e21f468f1504a6b9d65575cee1e073e91a50b`
  - 第一父提交：`06c8801b7fead45be4b4a06019e023fc14735dc7`（集成分支起点，= UI-003 `cb04d97` + 任务书提交）
  - 第二父提交：`e55b7934c3299045e48f7111e723c0e420381e63`（`feature/TP-API-001-R3-hardening` HEAD）
  - 共同祖先：`1a169337091c398ada581d8e2672aaa266e63e96`（R2）
- 合并范围：`git diff --name-status 06c8801 796e21f` → 37 个文件（新增 18，修改 19），+3612 / −177 行

## 一、冲突总览（共 2 处人工冲突 + 1 处自动合并）

| 文件 | 类型 | 冲突来源 | 解决方式 |
| --- | --- | --- | --- |
| `taskpilot/config.py` | 人工冲突 | 双方都改了 `APP_VERSION`：R3=`0.1.8-R3`，UI-003=`0.1.9` | 取 **`0.1.9-INT1`**（集成候选版，任务书 §目标版本明确）并加注释说明来源 |
| `taskpilot/ui/pages/dashboard_page.py` | 人工冲突 | R3 对工作台刷新逻辑的时区/统计改动，与 UI-003 对同一区域的重写重叠 | 保留 UI-003 的 `WorkbenchService.get_stats()` 服务链；R3 旧的 `repo.dashboard_stats` 直连链路在 UI-003 重写后已不存在，不复用；R3 的时区意图由 `WorkbenchService` 内 `business_now()` 吸收（见 P1-1 修复） |
| `taskpilot/repository.py` | 自动合并 | R3 改动与 UI-003 新增 5 个只读方法位于不同区域 | Git 自动合并成功，无冲突标记：双方方法共存（`workbench_stats`/`workbench_tasks`/`task_execution_summary`/`task_content_ledger`/`runtime_events`/`platform_of_external_id` 与 R3 改动同文件） |

## 二、逐项分析

### 冲突 1：`taskpilot/config.py`

- 冲突内容：版本常量。R3 分支交付时把 `APP_VERSION` 设为 `0.1.8-R3`；UI-003 分支设为 `0.1.9`。
- 分析：两者都是各自分支的版本标识，集成后必须有一个统一版本号，且不能保留任何一方旧值。
- 解决：`APP_VERSION = "0.1.9-INT1"`（任务书目标版本「0.1.9-INT1」），并写注释说明为 TP-INT-001 集成候选版。
- 验证：`tests/test_tp_int001.py::IntegrationLoadTests::test_version_is_int1` 断言版本号为 `0.1.9-INT1`；`tests/test_ui_framework.py:362` 的 `assertIn("0.1.9", title)` 因 `0.1.9-INT1` 含该子串天然通过（无需豁免）。

### 冲突 2：`taskpilot/ui/pages/dashboard_page.py`

- 冲突内容：`_refresh_impl`（工作台刷新主逻辑）。
  - UI-003 侧：整页重写为六区布局，刷新链路改为 `wb = self.win.workbench; stats = wb.get_stats()`（经服务层读取真实统计）。
  - R3 侧：在工作台刷新逻辑中改用了 `repo.dashboard_stats(today)` 直连，并带业务时区意图。
- 分析：UI-003 已重写该页，R3 侧引用的 `card_all` 等对象在 UI 版中不存在，无法原样保留；如照搬 R3 版本会破坏 UI-003 六区布局与数据链路。但 R3 的「业务时区统一」意图必须保留（任务书 §2 P1-1）。
- 解决（维持 UI-003 架构 + 吸收 R3 意图）：
  - `_refresh_impl` 保留 UI-003 的 `WorkbenchService.get_stats()` 服务链，并加注释「R3 业务时区在 WorkbenchService 内统一」。
  - 时区统一在服务层落地：`WorkbenchService.get_stats()` 与 `get_system_states()` 改用 `business_now()`（见 `df57a85`），而不是在页面层打补丁；页面 `extra_stats` 文案同步改「北京时间」。
- 验证：`tests/test_workbench_tp_ui003.py`、`tests/test_workbench_ui_tp_ui003.py`、`tests/test_tp_int001.py` 全部通过。

### 自动合并：`taskpilot/repository.py`

- R3 对 `repository.py` 的改动（`add_send_log` 等出口脱敏相关位置）与 UI-003 新增的 5 个只读查询方法不重叠，Git 自动合并成功。
- 人工复核：`platform_of_external_id`、`workbench_stats`、`workbench_tasks`、`task_execution_summary`、`task_content_ledger`、`runtime_events` 均在；无冲突标记残留。
- 后续补强：合并后集成测试暴露 `add_send_log` 的 `detail` 未脱敏，已在 `ae1c129` 补 `sanitize_text()`（属 R3 §2 出口补全，不是冲突解决本身）。

## 三、合并后复核

| 检查项 | 结果 |
| --- | --- |
| 冲突标记残留（`<<<<<<<` / `=======` / `>>>>>>>`） | 无 |
| `compileall -q taskpilot tests mock_platform main.py` | 通过无输出 |
| 全量回归 | 695 项 OK（0 失败 0 错误 0 跳过） |
| 合并提交父提交 | 双父 `06c8801` + `e55b793`，两条历史保留 |
| 源分支是否被改动 | 未改动（`feature/TP-API-001-R3-hardening`、`feature/TP-UI-003-workbench-redesign-r2` 原样） |
| `main` / `develop` / 标签 | 未动；仅 `v0.1.4` |

## 四、未采用的做法（明确记录）

- 未使用 `-X theirs` / `-X ours` 整文件或整目录覆盖；两处冲突均人工阅读双方代码后按「保留哪套架构、吸收哪项意图」逐项决策。
- 未删除任何一方新增文件；R3 的 18 个新增文件（`security_utils.py`、`time_utils.py`、`test_tp001r3.py`、R3 文档与日志）全部保留。
- 未对源分支做反向合并；等待独立审核。
