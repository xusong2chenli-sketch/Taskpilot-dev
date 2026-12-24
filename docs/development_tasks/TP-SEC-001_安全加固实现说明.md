# TP-SEC-001 安全加固实现说明

- 任务编号：TP-SEC-001（总路线 TP-ROADMAP-001 §62-65）
- 实施日期：2026-12-23
- 开发分支：feature/TP-UI-STD-002-ui004-redesign（本地，未提交，按用户要求全部开发完成后统一提交）
- 性质：真实实现（非模拟、非占位）。所有能力均有代码与功能测试证据。

## 1. 目标与范围

在 TP-LIC-001 软件授权基础上完成三层安全加固：

1. **日志输出端强制脱敏**：凭据、个人信息、标识符在写日志前打码，含异常堆栈。
2. **调度器授权门控**：开启后未授权/校验异常一律拦截任务执行（fail closed），默认关闭保持开发测试行为零变化。
3. **安全审计**：只读扫描配置、数据位置、日志目录、DPAPI 可用性与本地监听风险，输出不含敏感原文的风险清单。

不改动调度、发送、授权核心逻辑的行为语义；门控为新增旁路检查。

## 2. 威胁模型（本轮针对项）

| 威胁 | 场景 | 缓解 |
| --- | --- | --- |
| T1 日志泄露凭据 | 调试日志/异常堆栈带出 API Key、手机号、邮箱、身份证、IP、wxid | RedactingFilter 对插值后最终消息强制 sanitize_text；SecureFormatter 堆栈脱敏；过滤器自身异常时丢弃该条记录（fail closed） |
| T2 未授权执行任务 | 授权过期/换设备/解除后调度器仍发送 | `enforce_license_gate` 开启后 run_due 每轮实时 status(persist=False) 校验，未授权拦截本轮，任务保持原状态 |
| T3 校验被绕过 | status 调用抛异常时默认放行 | 异常同样拦截（fail closed），last_error 提示检查授权配置，不外泄异常原文 |
| T4 明文密钥落盘 | 配置中 API Key 未走 DPAPI 加密 | 审计检测 key_encrypted=False 且非空 → plaintext_api_key（提示不含原文） |
| T5 配置损坏被静默 | app_settings JSON 解析失败 | 审计报 config_corrupt，detail 不含原文 |
| T6 敏感状态文件异常 | license_state 缺失/损坏 | 审计报 sensitive_state_present / license_state_corrupt |
| T7 日志失控膨胀 | 无滚动/目录不可写 | 滚动 1MB×3 备份；审计检测不可写、备份数>4、总量>8MB |
| T8 意外开本地监听端口 | 代码引入 HTTP/socket 服务 | 审计静态扫描源码（.listen(/HTTPServer/TCPServer/QTcpServer/QHttpServer/socket bind），排除审计模块自身防自匹配 |
| T9 数据目录位置不当 | 敏感数据落在用户目录外 | 审计检查 DATA_DIR 是否在 Path.home() 内 |

历史已覆盖项（TP-API-001-R4 / TP-LIC-001 已实现）：DPAPI fail closed 存储、密钥不落 Git、令牌 HMAC 签名+设备绑定+防回拨、发送幂等与围栏。本轮不重复实现。

## 3. 实现清单

### 3.1 日志脱敏（taskpilot/logutil.py，重写）
- `RedactingFilter.filter()`：record.getMessage() → security_utils.sanitize_text 打码后回写 msg/args；任何异常 return False（该条丢弃）。
- `SecureFormatter.formatException()`：堆栈文本脱敏；脱敏失败返回固定占位"[异常堆栈已省略：脱敏处理失败]"，保留异常类别行。
- `setup_logging()` 幂等：已存在 RotatingFileHandler 时直接返回（修复重复初始化泄漏句柄）；新装 handler 统一挂 SecureFormatter + RedactingFilter。
- 常量：MAX_BYTES=1_000_000、BACKUP_COUNT=3。

### 3.2 授权门控（settings_service.py + scheduler.py）
- 设置键 `enforce_license_gate`；get_enforce_license 仅 "1"/"true"/"on"/"yes" 视为开（垃圾值=关）；set_enforce_license 存 "1"/"0" 并 logger.info 记录变更。
- Scheduler 构造新增 `license_service=None`（缺省自建默认实例，main_window 不传参保持兼容）。
- `_license_gate()` 返回 (allowed, reason)：开关关→放行；status 异常→(False,"授权状态校验异常，已拦截执行（请检查授权配置）")；licensed→放行；否则 (False,"软件授权未生效（<reason>），已拦截执行")。
- run_due 流程在节点门控之后插入 ⓪b 授权门控：拦截时 logger.warning + self.last_error=原因 + return []（任务状态零变化，不 claim）。

### 3.3 安全审计（security_audit.py，新建）
- `run_audit(db)` → findings 列表（code/level/detail），db=None→db_unavailable；sqlite 连接显式 try/finally close（Windows 临时文件锁教训）。
- 检查项与发现码：db_read_failed、config_corrupt、plaintext_api_key、sensitive_state_present、license_state_corrupt、path_check_failed、data_dir_outside_profile、log_dir_unwritable、log_stat_failed、log_rotation_anomaly、log_size_large、dpapi_unavailable、local_listener_risk、listener_scan_failed。
- `audit_summary(db)` → {findings, warn, info, clean}；`windows_acl_note()` 给出数据目录 NTFS ACL 人工核对提示。
- 所有 detail 均不含密钥/配置原文。

### 3.4 UI（license_page.py）
- 新增"安全加固"卡片：`enforce_check` 复选框（读写 get/set_enforce_license，toggled 回调写设置并提示影响；refresh 回填勾选态用 blockSignals 防回环）、`enforce_hint` 状态提示、`audit_btn` + `audit_label`（调用 audit_summary，展示 warn/info 计数与逐条 detail，最多 8 条）、`acl_label`（windows_acl_note）。
- 审计异常仅显示类型名，不外泄堆栈。

## 4. 测试证据（功能测试）

### tests/test_tp_sec_001.py（新建，25 项，全过）
- 日志脱敏 6：Authorization 键值打码、裸手机号/邮箱打码、正常消息不动、过滤器异常 fail closed、堆栈脱敏保留 ValueError 类别、setup_logging 安装 filter+幂等不叠加。
- 授权门控 7：默认关闭行为不变（任务照常 simulated）、开启+未激活拦截（返回 []、任务保持 pending、last_error 含"授权"）、合法激活放行、密钥轮换 A→B signature_invalid 拦截、过期令牌（时间注入签发+patch business_now）拦截、deactivate 后新任务仍拦截、服务异常 fail closed 且 last_error 不含异常原文 "LEAK"。
- 开关 2：默认关、set/get 往返与垃圾值=关。
- 审计 10：明文 key 标记且输出不含 PLAIN-KEY-VALUE、加密不误报、损坏 JSON 不含原文、license_state info/corrupt、无 local_listener_risk（当前源码静态守卫过）、日志目录正常、log_dir_unwritable 检测（文件冒充 DATA_DIR）、BrokenDb 桩→db_read_failed、summary shape、db=None→db_unavailable。

### 回归
- `PYTHONPATH=tests python -m unittest tests.test_tp_sec_001 tests.test_scheduler_extended tests.test_send_safety tests.test_license_service` → **122 项 OK**。
- `tests.test_ui_framework tests.test_workbench_tp_ui003` → **62 项 OK**。
- 授权页 offscreen 冒烟：新控件存在、默认未勾选、`_on_audit()` 输出"1 项提示、0 项风险"（sensitive_state_present，符合预期——测试库已写入 license_state）、开关置 True 后设置落盘且 refresh 回填一致，SMOKE OK。

## 5. 产品决策说明

- **门控默认关闭**：当前处于开发测试阶段，授权服务器未部署、签发为本地模拟（TP-LIC-001 已注明）。默认关闭保证既有调度行为零变化；正式发版前由用户在授权页显式开启，或后续 TP-REL-001 发布检查清单要求确认开启。
- **status(persist=False)**：门控每轮只读校验，不写水位线，避免高频调度导致无意义写盘。
- **审计为只读**：不修改任何配置/文件，可重复运行；交付/分享数据库前依据 audit 提示先脱敏。

## 6. 遗留事项

1. 门控开启状态下正式发版验证（TP-REL-001 检查项）。
2. 审计暂不覆盖"真实截图含客户信息"场景（截图属人工产物，靠规范约束，见 AI_DEVELOPMENT_RULES §日志脱敏）。
3. Windows ACL 检查为人工核对提示（脚本化需要管理员权限，暂缓）。
4. 本阶段所有文件在本地工作区，待全部开发完成、用户确认后统一提交 Git。
