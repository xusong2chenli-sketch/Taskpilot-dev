# TP-SET-001 系统设置与配置管理 实现说明

- 任务编号：TP-SET-001
- 总任务书：docs/development_tasks/TP-ROADMAP-001_剩余阶段连续开发总任务书.md §67-71
- 开发分支：feature/TP-UI-STD-002-ui004-redesign
- 版本归属：0.2.1 候选（未正式验收）
- 开发日期：2026-12-22 ~ 2026-12-23
- 测试口径：功能测试（用户 2026-12-22 指令：只做功能测试，快速推进）

---

## 1 任务目标（总任务书 §67-71）

建立统一的系统设置与配置管理入口，覆盖：

1. 统一配置入口：把分散在节点、平台、运行参数、安全门控的配置读写收敛到单一门面服务；
2. 类型/范围校验：非法输入拒绝写入；
3. 敏感字段掩码：API Key 等凭据在展示与审计中不得出现明文；
4. 变更审计：每次配置写入（含被拒绝的尝试）留下可追溯记录；
5. 危险操作前置校验：提供运行时有效性检查，供上层拦截危险操作。

核心设计约束：**不建立平行配置体系**，复用现有服务与其既有键，保证 UI 各页、调度、发送、授权行为零改变。

## 2 设计原则

### 2.1 门面模式，复用既有键

`taskpilot/services/config_service.py` 的 `ConfigService` 只是门面。所有落盘仍走各自既有键：

| 配置域 | 键 | 既有读写方 |
| --- | --- | --- |
| 节点身份 | node_config | NodeService |
| hnwb.net 平台 | api_config | ApiConfigService |
| sxjob.net 平台 | api_config_sxjob | ApiConfigService |
| 同步间隔 | sync_interval_seconds | SettingsService |
| 最大重试 | max_retries | SettingsService |
| 授权门控 | enforce_license_gate | SettingsService（TP-SEC-001） |
| 日志级别 | log_level（新增） | 本任务新增，启动时应用 |

因此设置页旧控件（同步间隔/重试）与新统一卡片共存不会互相覆盖——统一卡片读写与旧入口是同一批键。

### 2.2 审计只追加、值必掩码

新表 `config_change_logs`（见 §3.1）为追加式设计：只 INSERT，永不 UPDATE/DELETE。每行记录：键、分类、变更前后值（掩码后）、结果（success/rejected）、详情、创建时间。

敏感判定 `_is_sensitive(key)`：键名含 `api_key`/`key`/`secret`/`token` 之一即敏感；`set_platform` 的两处审计调用**额外强制 `sensitive=True`**，确保 from/to 两端的密钥值无论键名如何都不会以明文进入审计表。展示层统一复用 `mask_api_key`（形如 `****（已配置，长度 N）`），超长值截断。

### 2.3 校验失败拒写并记 rejected

类型/范围校验失败时：不写入任何持久化状态，仅写一条 `result=rejected` 的审计（含错误详情），返回 `{"ok": False, "error": ...}`，由 UI 汇总展示。校验规则：

- 同步间隔：整数且 5~3600 秒（复用 MIN/MAX_SYNC_INTERVAL）；非整数或超范围拒绝；
- 最大重试：整数且 0~10；
- 日志级别：大写归一化后必须 ∈ DEBUG/INFO/WARNING/ERROR；
- 节点 wxid：`normalize_wxid` 空或纯空格拒绝；
- 平台 base_url：`validate_base_url` 非法抛 ValueError 拒绝；未知平台码拒绝。

### 2.4 安全存储 fail closed

`set_platform` 委托 `ApiConfigService.save_config`，DPAPI 加密失败时保存被拒绝，ConfigService 不降级为明文落盘（与 TP-API/TP-SEC 口径一致）。

### 2.5 危险操作前置校验

`validate_runtime()` 返回 `{"allowed": bool, "reasons": [...]}`：

- 节点 state ≠ configured 或 wxid 为空 → allowed=False（拦截）；
- `enforce_license_gate=True` 且授权 status 读取异常或未 licensed → allowed=False（fail closed，与 TP-SEC-001 门控口径一致）；
- 正常情况放行。

供后续危险操作（清空、批量发送、重置等）在 UI 层调用，未通过则禁用/拦截。

## 3 实现清单

### 3.1 数据库（migrations v7 → v8）

`taskpilot/migrations.py`：

- `SCHEMA_VERSION` 7 → 8；
- 新增 `_migrate_7_to_8`：建 `config_change_logs` 表 + `idx_config_change_key` 索引 + `_seed_setting_raw_if_absent("log_level","INFO")`；
- 新增 `_seed_setting_raw_if_absent`：纯字符串键补播（与 `set_setting` 写入口径一致，不做 JSON 序列化）；
- 空库新建路径同步补播 `log_level` 默认键（保证新库与升级库一致）；
- 迁移登记处 `_MIGRATIONS` 增加第 8 项。

`taskpilot/database.py`：SCHEMA 字符串追加 `config_change_logs` 建表与索引（新库走 executescript(SCHEMA) 不经过迁移，两边都要有）。

### 3.2 服务层

- `taskpilot/services/config_service.py`（新建，约 320 行）：见 §2；
- `taskpilot/app.py`：`ensure_app_defaults()` 后调用 `ConfigService(repo).apply_log_level()`，启动时把持久化日志级别应用到 root logger（读取异常回退 INFO，不影响启动）；
- `taskpilot/ui/main_window.py`：`license_service` 装配之后新增 `self.config = ConfigService(repo, settings=..., node=..., api_configs=...)`，与既有服务共享同一批仓储/服务对象。

### 3.3 UI 层（settings_page.py）

- 新增 `ConfigAuditDialog`：只读展示 `change_history(limit=50)`，格式"时间 | 键 | 分类 | 变更前 → 变更后 | 结果"；
- `SettingsPage` 插入统一配置卡片：同步间隔（SpinBox 5~3600）、最大重试（SpinBox 0~10）、日志级别（ComboBox）、授权门控（CheckBox，勾选/取消均弹二次确认）、节点状态与平台掩码（只读标签）、保存/恢复默认/变更审计三个按钮、状态行；
- 保存逐项调用 `cfg.set_*`，失败项收集到状态行；授权门控切换单独走确认对话框后 `cfg.set_enforce_license`；
- 恢复默认仅调用 `cfg.reset_defaults`（见下），不清除节点身份与平台密钥；
- `refresh()` 回填统一配置（`_load_unified_config`）。

### 3.4 reset_defaults 边界

`reset_defaults(category=None)` 仅恢复运行参数：同步间隔（30）、最大重试（3）、日志级别（INFO）、授权门控（False）。明确**不**恢复：节点配置、平台密钥/地址（属身份与凭据，需用户显式操作）。分类参数（sync/send/security/runtime）便于后续按模块重置。

## 4 威胁模型与防护（本任务相关项）

| # | 威胁 | 防护 | 状态 |
| --- | --- | --- | --- |
| S1 | 配置写入口绕过校验污染运行参数 | ConfigService 统一校验，非法拒写并记 rejected | 已实现 |
| S2 | 审计记录泄露明文密钥 | set_platform 强制 sensitive=True；`_is_sensitive` 键名兜底；值掩码+截断 | 已实现 |
| S3 | DPAPI 不可用时明文落盘 | save_config fail closed，异常拒绝保存 | 已实现 |
| S4 | 危险操作在节点未配置/未授权时执行 | validate_runtime 拦截，门控 fail closed | 已实现（供上层调用） |
| S5 | 历史审计被篡改或删除 | 表只追加，无 UPDATE/DELETE 路径 | 已实现 |
| S6 | 恢复默认误清节点身份/密钥 | reset_defaults 仅动运行参数 | 已实现 |

## 5 测试证据

### 5.1 功能测试（tests/test_tp_set_001.py，21 用例）

```
$ PYTHONPATH=tests python -m unittest tests.test_tp_set_001 -v
...
Ran 21 tests in 4.112s
OK
```

覆盖：迁移 v8 表与种子、v7 升级保留数据（probe_key/log_level 复原）、同步间隔/重试范围拒绝、非法值写 rejected 审计、损坏 log_level 回退、空 wxid 拒绝、节点配置审计、**平台密钥明文永不出现在 get_platform 与 change_history**（含 `[REDACTED:openai_key]` 哨兵）、非法 URL/未知平台拒绝、沿用旧 key、门控开关审计、reset_defaults 及不动节点、validate_runtime（未配置节点拦截、配置后放行、强制授权未激活拦截、关闭放行）、审计只追加倒序与 limit。

### 5.2 回归套件（2026-12-23）

```
$ PYTHONPATH=tests python -m unittest tests.test_tp_sec_001 tests.test_scheduler_extended \
    tests.test_send_safety tests.test_license_service tests.test_ui_framework \
    tests.test_workbench_tp_ui003 tests.test_tp001r3 tests.test_tp_set_001
Ran 257 tests in 82.689s
OK
```

既有授权、调度、发送安全、UI 框架、API 接入测试全部通过，本轮改动无回归。

### 5.3 offscreen 冒烟

临时脚本以 `QT_QPA_PLATFORM=offscreen` 启动主窗口并切到设置页：`cfg_interval/cfg_retries/cfg_log_level/cfg_enforce/cfg_status` 控件均存在，`ConfigAuditDialog` 可正常构造；保存/恢复/审计按钮以局部变量创建并接入回调（未挂实例属性，属 UI 内部实现细节）。冒烟后临时脚本已删除。

## 6 调试记录（如实保留）

首轮 21 用例 1 failure + 1 error，修复过程：

1. **审计明文密钥**：`set_platform` 未传 `sensitive=True`，from/to 存了密钥明文 → 两处 audit 调用强制掩码；
2. **BaseCase 清理崩溃**（曾引发 22 errors）：`addCleanup(self.db.close if hasattr(...) else None)` 注册了 None → 删除该行，只保留 tmp.cleanup；
3. **新库 log_level 读到 None**：`_seed_setting_if_absent` 把值 `json.dumps` 成 `"INFO"`（带引号），读取口径不符 → 新增 `_seed_setting_raw_if_absent` 原样写入，两处调用替换；
4. **v7 升级用例断言 None**：测试里 `apply_migrations` 用独立连接且未提交即 close，迁移写入丢失 → 测试补 `conn.commit()` 后关闭。

全部为定位后的一次性修复，未反复试错。

## 7 产品决策与口径说明

- **统一入口为"读写门面"而非"新配置中心"**：刻意不引入新的通用 KV 抽象层，避免与既有 node/api/settings 三套服务语义冲突；所有校验与审计集中在 ConfigService，落盘仍各归其主。
- **审计表与日志文件脱敏双轨**：TP-SEC-001 已做日志输出端强制脱敏；本任务补的是"配置变更"这一结构化事件的审计，两者独立且互补。
- **授权门控默认关闭不变**：validate_runtime 只在门控开启时才因未授权拦截，保证对现有用户零行为变化（兼容设计）。

## 8 遗留事项

- `validate_runtime` 目前仅提供能力，尚未在清空/批量发送等具体危险操作上接线（待 TP-API-002/TP-OPS-001 阶段按需接入）；
- 变更审计表无清理/导出策略（数据量小，短期无需；长期归档待定）；
- 日志级别热切换仅应用到 root logger，未对 RotatingFileHandler 单独调级（当前单一 handler 场景足够）。

## 9 交付物清单

| 文件 | 动作 |
| --- | --- |
| taskpilot/migrations.py | 修改（v8 + raw 补播函数） |
| taskpilot/database.py | 修改（SCHEMA 补表） |
| taskpilot/services/config_service.py | 新建 |
| taskpilot/app.py | 修改（启动应用日志级别） |
| taskpilot/ui/main_window.py | 修改（装配 config） |
| taskpilot/ui/pages/settings_page.py | 修改（统一配置卡片+审计对话框） |
| tests/test_tp_set_001.py | 新建（21 用例，全过） |
| docs/development_tasks/TP-SET-001_系统设置与配置管理实现说明.md | 新建（本文档） |

Git 提交：按用户 2026-12-22 指令，本地开发全部完成并经用户确认后统一提交，本阶段不单独提交。
