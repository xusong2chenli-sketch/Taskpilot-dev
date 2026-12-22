# 文件修改清单 — TP-API-001-R3（0.1.8-R3）

日期：2026-12-23
分支：feature/TP-API-001-R3-hardening（基准 1a16933）

## 一、新增源码（2）

| 文件 | 说明 |
|---|---|
| taskpilot/security_utils.py | 统一递归脱敏：CREDENTIAL_KEYS/PERSONAL_KEYS、normalize_key、sanitize_payload（白名单模式）、redact_credentials、sanitize_text、safe_error_text；深度/长度保护 |
| taskpilot/time_utils.py | 业务时区 Asia/Shanghai（ZoneInfo，无 tzdata 固定 +08:00 回退）；business_now/business_now_str/to_business_naive/to_business_iso |

## 二、修改源码（17）

| 文件 | 改动 |
|---|---|
| taskpilot/adapters/real_api_adapter.py | 状态映射表按权威语义修订（1~7）；_to_local_naive 委托 time_utils；detail_raw/messages_raw/raw 递归脱敏＋messages JSON 解析脱敏；错误出口 sanitize_text；新增 list_interval=0.2 列表页间节流 |
| taskpilot/adapters/sxjob_api_adapter.py | strip_personal_fields 升级白名单递归；_to_local_naive 委托 time_utils；客户端 429/Retry-After/5xx/超时有上限指数退避＋抖动；fetch_tasks 分页保护（offset 回显/整页重复/重复 ID 去重/total 变化/max_records/部分进度不标成功）；错误出口 sanitize_text |
| taskpilot/adapters/mock_api_adapter.py | 时区转换委托 time_utils（固定上海，不依赖系统时区） |
| taskpilot/services/sync_service.py | redact_sensitive 委托 redact_credentials；_redacted_raw→sanitize_payload（保留说明文案）；error_text/reason 出口脱敏；synced_at 业务时区 |
| taskpilot/services/group_mapping_service.py | 群缓存白名单清洗（owner/owner_name 剔除，历史缓存读出再清洗）；_now 业务时区 |
| taskpilot/services/job_info_service.py | map_job_info raw 递归凭据脱敏 |
| taskpilot/services/api_config_service.py | last_sync_error 入口 sanitize_text；last_sync_at 业务时区 |
| taskpilot/services/node_service.py | 时间戳业务时区 |
| taskpilot/services/scheduler.py | local_now_str→business_now_str |
| taskpilot/services/task_group_service.py | 时间戳业务时区 |
| taskpilot/services/review_service.py | 两处时间戳业务时区 |
| taskpilot/services/send_authorization.py | 时间戳业务时区（租约时距计算两侧同钟自洽） |
| taskpilot/repository.py | 一处时间戳业务时区 |
| taskpilot/workers.py | 三处异常信号出口 sanitize_text |
| taskpilot/ui/pages/dashboard_page.py | 今日日期改用 business_now |
| taskpilot/ui/pages/group_page.py | 群主列固定显示「已脱敏」 |
| taskpilot/config.py | APP_VERSION 0.1.8-R2 → 0.1.8-R3 |

## 三、测试（新增 1＋最小调整 2）

| 文件 | 改动 |
|---|---|
| tests/test_tp001r3.py（新增） | 52 项专项：脱敏 15/时区 7/状态映射 5/回退守卫 5/节流 9/分页保护 10＋扩展桩（Retry-After/offset 回显/整页重复/重复 ID/total 变化/中途失败） |
| tests/test_real_api_tp001r2.py | 豁免调整：状态映射 2 处断言按权威语义重写；sxjob 重试夹具 3 处（max_retries=0×2、持续故障 times=999）——安全断言零放宽 |
| tests/test_real_api_tp001r1.py | 豁免调整：make_adapter 显式 list_interval=0（与 detail_interval=0 同先例），断言零改动 |

## 四、新增文档（8）＋日志（2）

- docs/递归脱敏设计说明_TP-API-001-R3.md
- docs/脱敏前后对照样例_TP-API-001-R3.md（全合成数据）
- docs/时区统一设计说明_TP-API-001-R3.md
- docs/状态映射核对说明_TP-API-001-R3.md
- docs/分页节流设计说明_TP-API-001-R3.md
- docs/服务接口兼容说明_TP-API-001-R3.md
- docs/测试豁免记录_TP-API-001-R3.md
- docs/测试报告_TP-API-001-R3.md
- docs/文件修改清单_TP-API-001-R3.md（本文件）
- docs/模拟与真实功能对照表_TP-API-001-R3.md
- docs/已知问题与下一步建议_TP-API-001-R3.md
- docs/交付报告_TP-API-001-R3.md
- docs/test_logs/full_regression_0.1.8-R3.log（622 项原始日志，git add -f 入库）
- docs/test_logs/special_0.1.8-R3.log（52 项原始日志，git add -f 入库）

## 五、明确未改动

- 数据库结构（SCHEMA_VERSION=6 零迁移）；模拟 HTTP 桩服务；发送引擎安全守卫（TP-015 遗留保持）；main/develop 分支；migrations.py 迁移时间戳（非业务口径）。