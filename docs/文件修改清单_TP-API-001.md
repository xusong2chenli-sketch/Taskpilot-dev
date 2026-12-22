# 文件修改清单（TP-API-001，0.1.8）

基线：b250bcf28ac5cc3345300d0b0a16fd178fece5be（feature/TP-UI-002-service-integration 收口）。分支：feature/TP-API-001-mock-platform-api。增量开发，未推倒重写、未删既有功能。

## 一、新增文件（源码）

| 文件 | 行数 | 说明 |
|---|---|---|
| mock_platform/__init__.py | 16 | 包声明（模拟专用标注） |
| mock_platform/__main__.py | 3 | python -m mock_platform 入口 |
| mock_platform/auth.py | 26 | ApiKeyAuth（X-API-Key hmac 恒定时间比较）+ generate_demo_key |
| mock_platform/data_store.py | 243 | MockDataStore（独立 SQLite，RLock；分页/增量严格大于/软删；canonical_iso 时间规范化） |
| mock_platform/task_service.py | 122 | MockTaskService + FaultInjector（11 种故障，次数限定自动复位） |
| mock_platform/server.py | 303 | ThreadingHTTPServer 路由 + MockPlatformServer 封装 + 命令行 main |
| mock_platform/fixtures/tasks.json | — | 26 条虚构任务（MOCK-API-001~026，十三类场景） |
| taskpilot/adapters/__init__.py | 10 | 适配器包 |
| taskpilot/adapters/mock_api_adapter.py | 189 | HttpMockApiAdapter（urllib 真实 HTTP；分页聚合/增量/错误映射/时区转换/health_check） |
| taskpilot/adapters/real_api_adapter.py | 33 | RealApiAdapter 占位（NotImplementedError，待 openapi.json） |
| tests/test_mock_platform_api.py | 721 | 专项 57 项（9 类，真实 HTTP） |

## 二、修改文件（8 个，+300/−16）

| 文件 | 改动 |
|---|---|
| taskpilot/config.py | APP_VERSION "0.1.7"→"0.1.8"（2 行） |
| taskpilot/migrations.py | API_CONFIG_DEFAULT 补 api_mode="mock"/incremental_cursor=None（4 行；**零 DDL，SCHEMA_VERSION 保持 6**） |
| taskpilot/repository.py | 新增 apply_external_content_update（单事务条件 UPDATE 白名单四字段+状态日志；allowed_from 保护）（+46） |
| taskpilot/services/api_config_service.py | MODE_MOCK/MODE_REAL 常量；get_config setdefault 两新键；set_api_mode（real 拒绝）/set_incremental_cursor/get_incremental_cursor；clear_config 清游标；record_sync_result 加 updated 键；test_mock_connection（真实 HTTP /health，lazy import 防循环）；**旧 test_connection 一字未动**（+69） |
| taskpilot/services/sync_service.py | _apply_content_change（updated_at 推进+内容差异才更新；wxid 变更不更新归属、不匹配置 paused；sending/终态保护）；import_tasks updated 计数+detailed 加 updated 键；_sync_now_locked 增量游标分支（supports_incremental；拉取成功即推进游标，单条坏数据不阻塞；整批失败或节点阻断保留旧游标）（+116） |
| taskpilot/ui/main_window.py | _build_sync_adapter/_sync_adapter_signature（mock+url+key 齐→HttpMockApiAdapter，否则旧 MockTaskAdapter）；apply_sync_settings 签名变化重建 adapter；on_sync_done 加"变更 X"、refresh 条件加 updated（+32/−6） |
| taskpilot/ui/pages/sync_page.py | API 模式下拉（real 项禁用）；模拟平台常驻横幅；refresh 回填模式；refresh_status 加"变更 X"；save_config 调 set_api_mode；test_connection 按模式分流；**status_label 原文案未动**（+45/−6） |
| tests/test_ui_framework.py | L355 标题版本断言 0.1.7→0.1.8（唯一书面豁免，已注释标注） |

## 三、新增文档与截图（docs/）

- API接口说明_模拟平台_TP-API-001.md、API字段映射说明_TP-API-001.md、模拟任务数据说明_TP-API-001.md、数据库兼容说明_TP-API-001.md
- 测试报告_TP-API-001.md、测试日志_TP-API-001.md（394 项全文）、新增测试日志_TP-API-001.md（57 项全文）、冒烟日志_TP-API-001.md
- 文件修改清单_TP-API-001.md（本文件）、新增功能说明_TP-API-001.md（含启动与操作说明）、已知问题与下一步建议_TP-API-001.md（含模拟/真实对照表+缺失文档清单）、交付报告_TP-API-001.md
- ui_screenshots_0.1.8/（13 张 PNG）
- README.md / CHANGELOG.md / TASKPILOT_PROJECT_STATE.md 增补 0.1.8 节

## 四、删除

无文件删除；无测试删除/跳过/放宽（除 1 处版本断言书面豁免）。
