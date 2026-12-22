# 文件修改清单（TP-API-001-R1 / 0.1.8-R1）

日期：2026-12-22 ｜ 分支：feature/TP-API-001-mock-platform-api ｜ 基线 HEAD：ba0a312760fb302f0a3dd490d376f15fceb27030

## 新增源码（6 文件）

| 文件 | 职责 |
|---|---|
| taskpilot/services/security_store.py | Windows DPAPI 加密/解密（ctypes crypt32，当前用户范围，UI_FORBIDDEN）；失败回退明文＋如实标记；解密失败返回空串不返密文 |
| taskpilot/services/group_mapping_service.py | 外部群 chat_id→本机企微群名映射（人工确认零自动关联）；群列表/标签缓存（app_settings 单键 external_group_mapping）；操作留痕上限 200 |
| taskpilot/services/job_models.py | JobInfo 统一职位标准对象（simulated 标注/raw 脱敏/missing_fields）；JobMessageBuilder 模板可配置（app_settings 键 job_message_template，未知占位符拒绝）；多职位拼接不静默丢失 |
| taskpilot/services/job_detail_url.py | URL 规则集中管理：/job/{id} 网页链接（首页实测）；/pages/jobs/detail 小程序路径 verified=False；ID 白名单防路径注入 |
| taskpilot/services/job_info_service.py | 职位 ID 解析（只认明确命名键，messages JSON 字符串递归，非法明确报错不猜测）；/job/info 获取与字段映射；build_task_message 端到端（任一失败整体拒绝） |
| tests/test_real_api_tp001r1.py | B/C 类 84 项专项（本地桩 ThreadingHTTPServer，仅 GET，故障注入 9 种，虚构脱敏数据） |

## 修改源码（10 文件）

| 文件 | 改动 |
|---|---|
| taskpilot/adapters/real_api_adapter.py | 占位重写为 HnwbReadonlyClient（仅 GET，X-Api-Key 头，错误分类 AUTH/SERVER/NETWORK/FORMAT，90002→AUTH，429 限流文案）＋RealApiAdapter（分页聚合、字段映射、raw 保留、空 Key 零请求防护、supports_incremental=False） |
| taskpilot/services/api_config_service.py | DPAPI 集成（_storage_view 加密落盘/get_config 解密回填/key_decrypt_failed）；set_api_mode 放开 real（须 url+key，清游标）；新状态 real_configured/connected_verified；test_real_connection 只读探测（成功唯一升级入口）；legacy test_connection 语义不动 |
| taskpilot/services/sync_service.py | _redacted_raw 增加嵌套 record["raw"] 凭据过滤（修复 Key 随快照落库缺陷） |
| taskpilot/ui/main_window.py | PlatformQueryWorker/BackgroundRunner 装配＋类级 trigger_platform_query 信号；submit_platform_query 防重叠；_build_sync_adapter real 分支；同步文案/结果弹框 real 分支"[真实只读同步]"；ApiConfigDialog DPAPI 提示与四态；_try_shutdown 停 platform_runner |
| taskpilot/workers.py | PlatformQueryWorker（finished/failed/skipped 信号，submit 防重叠，队列连接） |
| taskpilot/ui/pages/sync_page.py | real 选项启用＋模式文案切换（_apply_mode_texts）；refresh_status real 分支＋key_note；save_config 先存再切模式捕获 ValueError；test_connection real→后台探测；职位消息模板对话框入口 |
| taskpilot/ui/pages/group_page.py | 外部群标识映射区（拉取群列表/标签只读按钮、7 列映射表、建立/覆盖/解除映射、缓存展示；mock 模式明确提示仅真实平台提供） |
| taskpilot/ui/pages/task_page.py | TaskDetailDialog 职位消息预览按钮（仅外部任务；后台 task_detail→build_task_message；预览对话框只读展示消息/职位ID/链接，失败逐条错误） |
| taskpilot/ui/pages/dashboard_page.py | 连接状态四态映射；数据源文案按 adapter.simulated（mock 默认文案保留） |
| taskpilot/config.py | APP_VERSION="0.1.8-R1" |

## 修改测试（1 文件，3 处书面豁免）

tests/test_mock_platform_api.py：test_default_mode_mock_and_real_rejected（配置齐备后允许 real）、test_real_adapter_placeholder_rejects（NotImplementedError→SyncError FORMAT 空 Key 零请求）、test_mode_combo_and_banner（real 选项启用；mock 横幅断言保留）。依据 R1 任务书 §二/§六，详见已知问题清单 §四。**其余旧测试零删除/零跳过/零放宽。**

## 新增文档与资料（docs/）

OpenAPI接口映射 / job_info字段映射表 / 职位ID解析与messages结构说明 / 职位详情页面链接验证报告 / 职位消息生成示例 / 模拟与真实功能对照表 / 已知问题与下一步建议 / 测试报告 / 冒烟日志 / 文件修改清单 / 交付报告（均 _TP-API-001-R1.md）；test_logs/full_regression_0.1.8-R1.log＋new_tests_0.1.8-R1.log（原始日志，不入 Git 随 ZIP 交付）；ui_screenshots_0.1.8-R1/（16 张 PNG）。README/CHANGELOG/TASKPILOT_PROJECT_STATE 升 0.1.8-R1。

## 未改动（明确保留）

mock_platform/ 模拟服务全部原样；MockTaskAdapter/HttpMockApiAdapter 原样；调度器/发送安全/节点规则/数据库结构（沿用 v6，零迁移）；main/develop 分支未触碰。