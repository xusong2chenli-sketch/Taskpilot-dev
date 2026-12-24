# TP-OPS-001 运维加固 实现说明

- 任务编号：TP-OPS-001（TP-ROADMAP-001 §89-92）
- 实施日期：2026-12-24
- 分支：feature/TP-UI-STD-002-ui004-redesign（本地开发，按用户指令暂不提交 Git）
- 基准 Commit：6f7f8becbb6d67ba786c23e90b7253093e31b6e8（工作区含 TP-GROUP/LIC/SEC/SET/API-002/CALLBACK/NOTIFY 各阶段未提交改动）
- 状态：本地开发完成，待用户确认后统一提交

---

## 1. 目标与范围

为 TaskPilot 建立运维加固能力（总路线 §89-92）：数据库备份与恢复、完整性校验、日志轮转查看、运行诊断汇总、启动自检、异常崩溃兜底、软件更新检查口径。

范围边界（重要）：

- **已实现**：SQLite backup API 一致性备份、SHA-256 备份清单、恢复前强制校验与 pre_restore 安全副本、备份轮转（清单保留历史）、诊断汇总、启动自检、全局未捕获异常兜底、运维面板 UI（诊断/备份恢复/日志三 Tab，设置页入口）。
- **如实声明未实现**：软件更新检查——更新服务器未上线（TP-REL-001 范畴），`collect_diagnostics` 的 `update` 节固定返回 `not_configured` 并附说明，不伪造"已是最新"结论（fail closed）。
- **继承既有能力**：日志轮转由 `taskpilot/logutil.py` 既有 RotatingFileHandler 实现（单文件 5MB × 保留 3 份），落盘前经 RedactingFilter 脱敏；本任务新增其查看与诊断支撑，不重写轮转。

## 2. 架构

```
BackupService（services/backup_service.py）
  create_backup：源库存在性检查 → 磁盘余量 fail closed（<库大小+50MB 拒绝）
    → sqlite3 backup API 写 .part → os.replace 原子改名 → 落盘算 SHA-256
    → 追加 backup_index.json 清单 → prune 轮转（默认保留 10 份文件，
      更旧的删文件、清单标 status=pruned，历史不丢）
  verify_backup：文件存在 + SHA 匹配清单 + PRAGMA quick_check
  restore_backup：强制先校验（不过则拒绝、目标不动）→ 目标存在时自动
    pre_restore 安全副本（同样走 backup API+清单）→ copy2 覆盖 →
    清理 -wal/-shm → 恢复后 quick_check

OpsService（services/ops_service.py）
  startup_self_check：数据目录可写探针 / 库存在则 quick_check / 磁盘<50MB
    → 返回告警列表（不抛异常、不阻断启动；数据库不可用由入口另行处理）
  collect_diagnostics：环境/数据库/磁盘/日志/备份/调度六节独立容错汇总，
    update 节固定 not_configured 如实声明；输出不含密钥/wxid/客户信息
  list_log_files / read_log_tail：读取 logutil 滚动产物（尾部≤300 行、
    ≤1.5MB，按大小截断时丢弃不完整首行）

UI（ui/components/ops_panel.py，设置页「运维诊断…」入口）
  Tab1 运行诊断：collect_diagnostics + startup_self_check 渲染，脱敏展示
  Tab2 备份与恢复：列表/立即备份/校验所选/恢复所选…（恢复二次确认+提示重启）
  Tab3 运行日志：read_log_tail(300)

app.py
  sys.excepthook 全局兜底：logging(taskpilot.crash)+sanitize_text 脱敏弹窗
  启动时 startup_self_check，告警写日志（不弹窗、不阻断）
```

## 3. 关键设计决策

- **一致性快照**：用 SQLite 原生 backup API 而非复制 .db 文件，避免正在写入的库被拷出撕裂快照；先写 `.part` 再 `os.replace` 原子改名，中断不产生半份备份。
- **fail closed**：磁盘不足、清单校验失败、源库损坏一律拒绝并抛 `OpsError`（原因已脱敏），绝不产出/使用可疑数据。
- **恢复安全链**：恢复前强制 `verify_backup`；被覆盖的现库先生成 `pre_restore` 副本入清单，可再回退；恢复后 quick_check 失败时提示用 pre_restore 副本回退。
- **历史不丢**：prune 只删文件，`backup_index.json` 记录保留并标 `status=pruned`，满足"历史只追加"的文档管理约束。
- **脱敏贯穿**：清单只含文件名/大小/SHA/时间/结构版本；诊断输出经字段白名单；异常弹窗经 `sanitize_text`；调度器子项异常只记录异常类型名，不带原始消息。
- **更新检查**：`UPDATE_CHECK_STATE = "not_configured"`，UI 如实显示"更新服务器未上线"，符合"不得把未实现写成已完成"红线。

## 4. 修改文件清单

| 文件 | 类型 | 说明 |
|---|---|---|
| taskpilot/services/backup_service.py | 新建 | 备份/校验/恢复/轮转/清单 |
| taskpilot/services/ops_service.py | 新建 | 自检/诊断/日志读取 |
| taskpilot/ui/components/ops_panel.py | 新建 | 运维面板三 Tab |
| taskpilot/ui/pages/settings_page.py | 修改 | 底部新增「运维诊断…」入口 |
| taskpilot/app.py | 修改 | 全局异常兜底 + 启动自检 |
| tests/test_tp_ops_001.py | 新建 | 32 项功能测试 |

## 5. 测试结果（详见 docs/test_logs/test_TP-OPS-001_20261224.log）

- 专项功能测试 `tests.test_tp_ops_001`：**32/32 OK**（复跑 3.916s）
- 回归 `test_tp_set_001 + test_tp_callback_001 + test_tp_notify_001`：**77/77 OK**（13.130s）
- 全量 discover：见测试日志（基线 973 项 + OPS 新增，既有 4 项 UI 基线失败口径见 PROJECT_STATUS）
- 测试覆盖：备份成功+清单、源库缺失拒绝、磁盘不足 fail closed 无残留、源库损坏拒绝、SHA 篡改检测、文件缺失检测、恢复往返数据一致、pre_restore 副本生成且可校验、篡改备份拒绝恢复且目标库不动、wal/shm 清理、轮转保留 N 份且清单标 pruned、prune 后校验优雅失败、清单坏 JSON 回退重建、自检（健康无告警/损坏库告警/缺库不误报/不抛异常）、quick_check 诊断、日志列表排序/尾部行数/大小截断/缺失提示、诊断六节齐全+update not_configured+schema v9、调度子项异常隔离且不泄露原始消息、无可选服务时降级、输出无密钥材料、OpsPanelDialog offscreen 构造+三 Tab+刷新冒烟。

## 6. 已知限制与遗留

- 备份目录默认 `DATA_DIR/backups`，未提供用户自定义目录（可后续在设置页扩展）。
- 日志查看为只读尾部，无关键字过滤/翻页（面板场景够用）。
- 更新检查功能本体属 TP-REL-001，本任务只落"如实未配置"口径。
- 真机（非 offscreen）DPI/托盘展示未在本阶段人工验证，与既往口径一致，留用户确认阶段。
