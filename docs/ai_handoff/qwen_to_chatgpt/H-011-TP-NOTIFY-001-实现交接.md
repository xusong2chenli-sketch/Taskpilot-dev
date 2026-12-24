# H-011 TP-NOTIFY-001 通知机制实现交接

- 交接编号：H-011
- 关联任务：TP-NOTIFY-001（TP-ROADMAP-001 §84-87）
- 提交方：Qwen
- 创建日期：2026-12-24
- 状态：待 ChatGPT 审核
- 分支：feature/TP-UI-STD-002-ui004-redesign
- 本地 HEAD（完整 40 位）：6f7f8becbb6d67ba786c23e90b7253093e31b6e8
- 工作区状态：本阶段及此前多个阶段（GROUP/API-002/LIC/SEC/SET/CALLBACK/NOTIFY）改动均**未提交**——按用户指令"全部开发完成并经用户确认后统一提交 Git"，本轮无新 Commit，提交后回填 SHA。

---

## 一、本阶段完成内容

1. **通知规则引擎（真实实现）**：taskpilot/services/notify_service.py
   - 订阅 TP-CALLBACK-001 事件总线五类事件 → 六分类通知（sync_error / send_success / send_failed / review_pending / license_reminder / system_error）
   - 渠道与分类开关（app_settings 单键 notify_config，JSON，merge_config 非法值钳制绝不抛异常）
   - 重复抑制：同 dedup_key 窗口内合并 suppress_count+1，不重复打扰；授权到期预警按日去重（全天一条）
   - 频率限制：每分类每分钟上限（默认 6），超限直接丢弃不落库
   - 敏感内容控制：标题/正文只取摘要字段并过 sanitize_text，正文硬截断 200 字；完整任务内容/客户信息/密钥不入通知
   - 失败隔离双保险：handle_event 全量 try/except＋总线订阅方异常隔离，通知故障绝不影响任务执行
   - 线程模型：服务只写 SQLite 短事务不触碰 Qt；UI QTimer 3s 轮询 pending，天然线程安全
2. **数据库 SCHEMA v8→v9**：notifications 表（pending/shown/read 三态+suppress_count）+idx_notify_status/idx_notify_dedup；_migrate_8_to_9 迁移+空库补播 notify_config 种子
3. **UI 集成**：
   - topbar 铃铛按钮+未读徽标（0 隐藏/99+ 封顶）+notification_requested 信号
   - components/notify_center.py：NotificationDialog（最近 50 条/刷新/全部已读/设置入口）+NotifySettingsDialog（全部配置项可视化编辑）
   - main_window：EventBus→NotificationService 装配（与 sync/scheduler 同总线）；授权状态迁移发布点+到期预警挂 _refresh_license_badges；轮询→QSystemTrayIcon 托盘气泡（级别映射 Critical/Warning/Information）+徽标刷新
4. **静默口径（有意设计）**：task.sync.completed 不通知（防每轮刷屏）；retry_wait 中间态不通知；授权恢复正常不弹通知

## 二、测试证据

- 专项：tests/test_tp_notify_001.py **30/30 OK**（5.31s，文档收尾阶段复跑确认）——覆盖配置合并钳制、六分类映射、模拟强制标注、中间态静默、抑制合并计数、限频丢弃、按日去重、脱敏（假密钥 sk-nf001-SECRET-9876543210 断言不落库）、生命周期三态、迁移 v9、未订阅零影响、回调异常隔离、offscreen UI 冒烟
- 受影响回归：test_tp_callback_001 + test_api_sync + test_scheduler_extended + test_tp001r3 + test_tp_set_001 **198/198 OK**（66.7s）
- 全量：**973 项，仅 4 项既有 UI 基线失败**（test_system_states_truthful、test_ui_std002_redesign ×3——与本轮改动文件不相交，与 CALLBACK 轮次基线一致，归 TP-UI 线）
- 断言同步：tests/test_tp_set_001.py 两处 v8 断言更新为 v9 口径（非功能失败）
- 日志：docs/test_logs/test_TP-NOTIFY-001_20261224.log
- 截图：tmp_notify_main_window.png / tmp_notify_center.png / tmp_notify_dialog_smoke.png（**offscreen 渲染产物，非真机桌面截图**，仅作功能存在性证据，如实声明）

## 三、真实 / 模拟 / 阻塞声明

| 项 | 定性 |
|---|---|
| 规则引擎、抑制/限频/脱敏、SQLite 持久化、迁移 v9 | 真实实现，已测试 |
| 应用内通知中心 + 未读徽标 | 真实实现（Qt 组件，offscreen 冒烟通过） |
| 系统托盘气泡（QSystemTrayIcon.showMessage） | 真实 Windows 托盘 API；本会话无显示器，离屏环境仅验证代码路径，真机显示效果待用户确认 |
| send_success 通知 | 数据源 MockWeComSender，标题/正文/extra 强制模拟标注，不代表真实发送 |
| 企业微信/飞书外部推送渠道 | **未接入，挂阻塞**——对端契约缺失＋ISS-002 真实企微发送未接入；未伪造任何外部渠道 |
| 通知过期清理/归档 | 未实现，归 TP-OPS-001 |

## 四、请 ChatGPT 审核要点

1. 六分类与静默口径（sync.completed 不通知、retry_wait 不打扰、恢复态不弹）是否符合 §84-87"同步异常、发送结果、待人工确认、授权到期"四类场景覆盖要求。
2. 通知失败绝不影响任务执行的验证方式（handle_event 全量隔离 + 总线错误隔离双保险 + test_notify_failure_does_not_break_bus）是否可接受。
3. 外部 IM 渠道挂阻塞、仅实现应用内+系统托盘的处理是否符合"无对端契约时只实现可测试内部接口"授权口径。
4. SCHEMA v9 迁移与 notify_config 单键存储方案是否与既有 set/lic 配置键管理模式一致。
5. offscreen 截图作为证据受限环境产物的定性是否可接受。

## 五、下一阶段

TP-OPS-001（§89-92，运维加固：备份/恢复/日志轮转/数据清理）——将承接通知表归档清理口径。待 H-011 审核意见若含规则修订将先行调整。
