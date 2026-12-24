# TP-REL-001 实现说明 —— Windows 打包与发布验收（0.2.1 候选版）

- 任务编号：TP-REL-001
- 阶段：TP-ROADMAP-001 阶段 11（最终阶段）
- 日期：2026-12-24
- 分支：feature/TP-UI-STD-002-ui004-redesign
- 本地 HEAD：6f7f8becbb6d67ba786c23e90b7253093e31b6e8
- 版本口径：**0.2.1 候选版**。本阶段仅完成本地开发打包与冒烟验收，**未经 ChatGPT 独立总验收，不构成正式发布**。
- Git 状态：本轮**未 commit / 未 push**（按用户要求，全部阶段本地开发完成后统一等待确认再提交）。

---

## 一、构建环境（真实核验）

| 项目 | 值 | 核验方式 |
|------|-----|----------|
| 操作系统 | Windows 10 Home 10.0.19045（64 位） | 系统信息 |
| Python | 3.14.6 | `python --version` |
| PyInstaller | 6.22.3 | `pip show pyinstaller`（本阶段安装） |
| GUI 框架 | PySide6（随项目依赖） | requirements / 实际导入 |
| 数据库 schema | SCHEMA_VERSION = 9 | `taskpilot/migrations.py` + 冒烟日志实测 |
| 应用版本 | APP_VERSION = "0.2.1" | `taskpilot/config.py` |

## 二、构建命令与产物

打包命令（onedir 绿色版，无安装向导）：

```
python -m PyInstaller --noconfirm --clean --windowed --name TaskPilot_0.2.1 main.py
```

- 入口脚本：仓库根目录 `main.py`（`from taskpilot.app import main; raise SystemExit(main())`）
- 构建模式：`--windowed`（无控制台）+ `--onedir`（默认）+ `--clean`
- 未使用 `--add-data`：全仓代码核查（`sys._MEIPASS` / 资源路径引用）无外部资源文件依赖，UI 样式与图标均由 Python 代码内联定义，故打包只需纯代码。
- bootloader：runw.exe（Windows-64bit-intel），构建日志末行 `Build complete!`，退出码 0，耗时约 155 秒。

### 产物清单与真实 SHA-256

| 产物 | 路径 | 大小 / 数量 | SHA-256 |
|------|------|-------------|---------|
| 主程序 | `dist/TaskPilot_0.2.1/TaskPilot_0.2.1.exe` | 单文件 | `ef61ce6216a3495bd939dfd324c58a5c8b180ec7c40d6ffa50a29a6b4b014e1f` |
| onedir 目录 | `dist/TaskPilot_0.2.1/` | 204 个文件，约 101 MB | 目录整体见下方 zip |
| 便携压缩包 | `dist/TaskPilot_0.2.1_win64_portable.zip` | 42,141,479 字节 | `51e99974ab038052236ec262efd0ab86c62f7dfd2ff0dcca594ee0a152af9422` |

哈希由 Python `hashlib.sha256` 实际计算（非示例值）。仓库中另存在历史无关产物 `dist/TaskPilot_开发测试版_0.1.8-R1.zip`，本阶段未触碰。

## 三、EXE 冒烟测试（真实执行）

**方法**：设置 `TASKPILOT_DATA_DIR` 指向仓库内临时目录，后台启动 `TaskPilot_0.2.1.exe`，等待约 12 秒后用 `tasklist` 核验进程，检查临时数据目录生成物，随后 `taskkill //F` 终止并确认进程消失。

**为什么用临时数据目录**：程序默认数据目录为 `~/.taskpilot`（即用户真实开发库）。为避免测试污染真实数据，本次强制以环境变量重定向；`config.py` 原生支持该开关，属既有设计而非临时 hack。

实测结果：

| 检查项 | 结果 |
|--------|------|
| 进程存活 | 是，PID 7264，工作集约 143,604 KB |
| `taskpilot.db` 生成 | 是，118,784 字节 |
| `logs/taskpilot.log` 生成 | 是，1,453 字节 |
| 数据库初始化 | `新建数据库，schema 版本 9（节点未配置）` —— 迁移链在冻结产物中正常执行 |
| 事件总线订阅 | 5 路全部注册（task.sync.failed / task.send.result / task.status_changed / license.state_changed / system.error） |
| 调度门控 | 每 5 秒 WARNING：节点状态 unconfigured，本轮不执行任何任务 —— 未配置节点时 fail closed 行为正确 |
| 通知抑制 | `system_error:run_due.node_gate` 抑制合并生效（同 key 不重复刷屏） |
| 启动异常 / 崩溃 | 无 ERROR、无 traceback、无闪退 |
| 终止 | `taskkill //PID 7264 //F` 后进程数归 0；后台包装进程退出码 1（由外部强制终止导致，非程序自身异常） |
| 临时目录清理 | 测试完成后已删除 `smoke_rel_tmp/`，未残留 |

日志完整内容见 `docs/test_logs/test_TP-REL-001_20261224.log`。

**限制如实声明**：冒烟在**构建机同一环境**完成，只证明「打包产物能启动、初始化数据库、调度与通知链路运行、无崩溃」，不等同于干净环境验证。

## 四、兼容性矩阵（严格区分已验证 / 未验证）

| 项 | 状态 | 依据 |
|----|------|------|
| 打包成功（onedir，Py3.14.6 + PyInstaller 6.22.3，Win10 x64） | **已验证** | 构建退出码 0 + 产物存在 |
| EXE 启动与数据库迁移（schema v9） | **已验证** | 冒烟日志 |
| 路径含中文 | **部分验证** | 构建与冒烟路径实际含中文（`TaskPilot_开发测试版_0.1.4`），运行正常 |
| 路径含空格 | **未验证** | 本次路径无空格，未单独构造验证 |
| 干净 Windows 环境（未装 Python）安装 | **未验证** | 仅有构建机；无第二台干净机器或虚拟机 |
| 非管理员权限运行 | **未验证** | 构建机当前权限，未做降权测试 |
| 缺少 VC 运行时 / 依赖缺失 | **未验证** | 未移除系统依赖复现 |
| 杀毒软件误报排查 | **未验证** | 未提交任何杀软扫描或白名单验证，仅知 PyInstaller onedir 属常见误报对象，发布时需提示用户加白 |
| 断网运行 | **未验证** | 未做断网场景实测（代码层面网络调用均有异常处理与超时，但无打包态实测证据） |
| 升级安装 / 升级失败回滚 | **未验证** | 未构造 0.2.0 → 0.2.1 覆盖升级演练 |
| 卸载后数据保留策略 | **已设计、未打包态验证** | 数据目录 `~/.taskpilot` 与程序目录分离，删除程序不动数据；备份目录 `~/.taskpilot/backups`；本次因无安装器，仅确认目录结构层面隔离 |
| 125% / 150% DPI 打包态渲染 | **未验证** | DPI 表现仅在源码态做过布局检查（TP-UI-STD-002 系列），打包态未逐档截图 |
| 安装包（Setup/MSI） | **未实现** | 本阶段只产出 onedir 绿色版 + zip，未编写 Inno Setup/NSIS 脚本，任务书「EXE/安装包」中的安装包部分**未交付** |
| 自动更新下载与安装 | **未实现** | 更新服务器未上线；诊断面板 `update` 固定标注 `not_configured`，未伪造 |

## 五、全流程业务串测（模拟口径）

链路：平台任务同步（模拟标识）→ 本地入库 → wxid 校验 → 群规则校验 → 调度 → 模拟发送 → 状态记录 → 日志与通知 → 备份恢复。

| 环节 | 实现程度 | 证据来源 | 说明 |
|------|----------|----------|------|
| 平台任务同步（模拟） | **已实现（模拟）** | TP-API-001 系列专项测试 | 模拟平台与真实只读适配器分离；带 Key 的真实平台联调**未完成**（挂阻塞，密钥待安全渠道提供） |
| 平台任务同步（真实） | **部分实现** | `real_api_adapter.py` 只读 GET 客户端 | 只读探测有实现，真实带 Key 全流程未验证，不得称生产可用 |
| 本地入库 | **已实现** | TP-API-001-E / 迁移测试 | schema v9，重复同步去重、平台命名空间隔离有测试覆盖 |
| wxid 单节点校验 | **已实现** | TP-ENG-001-R1 专项（空/NULL/纯空格/不匹配全拦截） | fail closed，不自动放宽 |
| 群规则校验 | **已实现** | TP-GROUP-001 专项 | 无群配置任务拦截 |
| 调度 | **已实现** | TP-ENG-001-R1 专项 + 冒烟日志门控证据 | 门控与不阻塞 UI 线程已验证 |
| 发送（模拟） | **已实现（模拟）** | Mock Sender，结果强制标注 `SIMULATED` | 冒烟日志与既有测试确认 |
| 发送（真实企微） | **未实现** | —— | **本阶段未实现真实企业微信发送，不得包装成真实业务验收** |
| 状态记录 | **已实现** | send_logs 落库 + 账簿展示 | 落库前 sanitize_text 脱敏 |
| 日志与通知 | **已实现（应用内）** | TP-NOTIFY-001 专项 30 项 + 冒烟抑制合并证据 | 外部 IM 渠道（企微/飞书推送）**挂阻塞未实现** |
| 备份与恢复 | **已实现** | TP-OPS-001 专项（含恢复往返、篡改拒绝、磁盘不足 fail closed） | SQLite backup API 一致性快照 + SHA-256 清单 |

结论：**除真实企微发送、真实平台带 Key 联调、外部 IM 推送渠道、自动更新之外，链路各环节代码与测试均已具备**；上述缺口全部如实标注，未以模拟结果冒充真实业务验收。

## 六、安装 / 使用 / 卸载与数据策略

- 安装：解压 `TaskPilot_0.2.1_win64_portable.zip`，保留目录结构，双击 `TaskPilot_0.2.1/TaskPilot_0.2.1.exe`。**不得只拷贝 EXE**（onedir 需同目录 `_internal`）。
- 首次启动：自动创建 `~/.taskpilot`，执行建表与迁移至 schema v9；节点 wxid 未配置时调度自动门控，不执行任何发送。
- 数据位置：数据库 `~/.taskpilot/taskpilot.db`，日志 `~/.taskpilot/logs/taskpilot.log`（轮转 5MB×3），备份 `~/.taskpilot/backups`（清单 `backup_index.json`，默认保留最近 10 份）。可用环境变量 `TASKPILOT_DATA_DIR` 重定向。
- 卸载：直接删除程序目录即可，**不会**触碰 `~/.taskpilot`；如需彻底清除业务数据，用户须自行删除该目录（其中含数据库与备份，删前建议先在运维面板做备份）。
- 杀软提示：PyInstaller 单目录产物属常见误报对象，如遇拦截请将程序目录加入信任区（此项**未经实测**，为通用工程提示）。

## 七、遗留问题清单

1. **安装包未制作**：仅有 onedir 绿色版 + zip，缺 Setup/MSI 与安装向导。
2. **兼容性矩阵大面积未验证**：干净环境、非管理员、空格路径、杀软、断网、升级回滚均需目标环境实测。
3. **真实企微发送未实现**：仍为 Mock Sender。
4. **真实平台带 Key 联调未完成**：hnwb 旧密钥已暴露禁用、轮换密钥待安全渠道提供；sxjob 本次无真实请求。
5. **外部 IM 推送渠道未实现**：通知仅应用内 + 系统托盘。
6. **自动更新未实现**：更新服务器未上线，诊断如实 `not_configured`。
7. **全量回归 4 项既有 UI 基线失败**：`test_tp_int001.test_system_states_truthful` 与 `test_ui_std002_redesign` 三项（侧栏宽度 / 状态卡图标 / 四统计卡），属 UI 视觉遗留，与本轮打包改动无关。REL 最终全量基线（offscreen + PYTHONPATH=tests，标准命令）：**Ran 1005 tests / failures=4 / errors=0（433.357s）**，与 TP-OPS-001 收口基线一致，无新增回归；未删测试、未跳过、未放宽断言。
8. 备份目录自定义、日志过滤与关键词检索留后续迭代。

## 八、交付物索引

- 本说明：`docs/development_tasks/TP-REL-001_实现说明.md`
- 测试日志：`docs/test_logs/test_TP-REL-001_20261224.log`
- 交接报告：`docs/ai_handoff/qwen_to_chatgpt/H-013-TP-REL-001-实现交接.md`
- 打包产物：`dist/TaskPilot_0.2.1/`、`dist/TaskPilot_0.2.1_win64_portable.zip`
- 同步更新：`docs/PROJECT_STATUS.md`、`docs/ITERATION_LOG.md`、`CHANGELOG.md`、`docs/ai_handoff/archive/INDEX.md`
