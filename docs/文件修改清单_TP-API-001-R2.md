# 文件修改清单（TP-API-001-R2 · 0.1.8-R2）

日期：2026-12-22 ｜ 分支：feature/TP-API-001-mock-platform-api ｜ 基线：63cde77（第一阶段取证提交）

## 一、源码（12 改 ＋ 1 新增）

| 文件 | 类型 | 改动要点 |
| --- | --- | --- |
| taskpilot/adapters/sxjob_api_adapter.py | 新增 | sxjob.net 只读适配器：SxjobReadonlyClient（X-Api-Key 头、错误矩阵 422+90006→AUTH 等）＋SxjobApiAdapter（total 驱动分页、职位→统一任务对象、个人敏感字段剔除、paused 待人工配置、消息经 JobMessageBuilder 生成） |
| taskpilot/adapters/real_api_adapter.py | 修改 | P0-1 列表→逐条详情→messages→职位 ID→组合统一对象；详情失败记 ID＋原因不垮批；detail_interval 限频；P0-2 parse_to_wxids/type 区分/群映射解析/多群与未映射 force_paused；数字状态映射表 map_real_status（status=3 推送中不再发送）；push_start_at 时区统一；delayed_time 仅透传；wxid 不回填 |
| taskpilot/services/sync_service.py | 修改 | redact_sensitive 递归脱敏（dict/list/tuple、大小写不敏感）；dedup_key 平台前缀（hnwb 旧记录零变化）；detail_error/unsupported 跳过计数；force_paused 仅 pending 强制 paused（终态不覆盖）；非 pending 允许空群/消息；新增统计 inserted_paused/skipped_detail_error/skipped_unsupported_type；adapter None→NotImplementedError（未配置平台跳过） |
| taskpilot/services/api_config_service.py | 修改 | 双平台常量与独立存储键（api_config / api_config_sxjob）；sxjob 默认根兜底；save_config sxjob 齐备即 real_configured；test_real_connection 按平台分发；protect_secret 失败整体拒绝（fail closed）；record_sync_result 含三新计数键 |
| taskpilot/services/group_mapping_service.py | 修改 | 按平台独立存储键（external_group_mapping / external_group_mapping_sxjob），两平台映射互不混用 |
| taskpilot/services/security_store.py | 修改 | DPAPI fail closed：非 Windows/加密失败抛 SecretStoreError，禁明文回退；旧明文兼容读取；解密失败明确标记 |
| taskpilot/models.py | 修改 | ExternalTask 增 platform 字段并随 to_record 输出 |
| taskpilot/workers.py | 修改 | SyncWorker 支持 extra_services：双平台同轮串行、逐平台异常隔离、结果聚合 {"multi":True,"platforms":…}；无 extras 保持旧形状 |
| taskpilot/ui/main_window.py | 修改 | api_configs/group_mappings/sync_services 三字典装配；apply_sync_settings 双平台签名重建；分平台同步结果弹框；主表追加第 13 列「平台来源」；旧属性兼容指向 hnwb |
| taskpilot/ui/pages/sync_page.py | 修改 | 平台切换下拉（hnwb/sxjob）分别配置/测试连接/查看结果与错误；sxjob 隐藏 API 模式行（固定真实只读）；横幅/副标题/按钮文案如实区分；同屏展示另一平台摘要；fail closed 保存提示 |
| taskpilot/ui/pages/group_page.py | 修改 | 外部群平台切换（ext_platform_combo）；按平台取映射服务；sxjob 无群接口如实提示（不虚构） |
| taskpilot/ui/pages/task_page.py | 修改 | sxjob 任务详情预览：展示已存消息与平台真实短链（无按 ID 查询接口，不做在线刷新、不虚构 live 预览） |
| taskpilot/config.py | 修改 | APP_VERSION → 0.1.8-R2 |

## 二、测试（2 改 ＋ 1 新增）

| 文件 | 类型 | 说明 |
| --- | --- | --- |
| tests/test_real_api_tp001r2.py | 新增 | R2 专项 92 项（9 个测试类：sxjob 客户端/映射/引擎、hnwb 链路、递归脱敏、双平台 8 条要求、DPAPI fail closed、UI 双平台装配） |
| tests/test_real_api_tp001r1.py | 修改 | 84 项按 R2 新语义最小调整（列表桩去 message、详情桩补齐、未映射不进 group_name、paused 待处理等），逐项豁免见 docs/旧测试调整豁免记录_TP-API-001-R2.md |
| tests/test_api_sync.py | 修改 | 仅主表列数 12→13（平台来源列），前 12 列断言原样保留 |

## 三、文档与资料（新增）

- docs/旧测试调整豁免记录_TP-API-001-R2.md
- docs/测试报告_TP-API-001-R2.md
- docs/文件修改清单_TP-API-001-R2.md（本文件）
- docs/交付报告_TP-API-001-R2.md
- docs/已知问题与下一步建议_TP-API-001-R2.md
- docs/模拟与真实功能对照表_TP-API-001-R2.md
- docs/test_logs/new_tests_0.1.8-R2.log（R2 专项 92 项原始日志）
- docs/test_logs/full_regression_0.1.8-R2.log（全量 570 项原始日志）
- docs/test_logs/r1_recheck_0.1.8-R2.log（R1 复跑 84 项原始日志）
- docs/test_logs/screenshots_0.1.8-R2.log（截图运行日志）
- docs/ui_screenshots_0.1.8-R2/（10 张 Windows 实际运行截图）

第一阶段已入库资料（本阶段沿用）：docs/development_tasks/TP-API-001-R2.md（正式任务书）、docs/sxjob_api_probe_report.md、docs/接口取证与字段映射报告_TP-API-001-R2第一阶段.md、docs/evidence_TP-API-001-R2/（5 份脱敏报文）。

## 四、未改动（明确保留）

- 模拟平台服务 mock_platform 与 57 项模拟专项测试：零改动。
- 数据库 schema：零迁移（SCHEMA_VERSION=6 不变；双平台配置/映射走 app_settings 单键 JSON，跨平台去重走既有 external_task_id UNIQUE 列）。
- UI 主框架（TP-UI-001 三段式布局/十页菜单/公共组件/主题）：零推翻，仅增量。
- main/develop 分支：未触碰；未合并、未打 Tag。