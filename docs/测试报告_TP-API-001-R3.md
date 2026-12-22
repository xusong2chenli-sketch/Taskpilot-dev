# 测试报告 — TP-API-001-R3（0.1.8-R3）

日期：2026-12-23
分支：feature/TP-API-001-R3-hardening（基准 1a16933，任务书提交 36076dd）
环境：Windows 11 Pro 22631；Python 3.14.6；PySide6；QT_QPA_PLATFORM=offscreen；NO_PROXY=127.0.0.1,localhost

## 一、结果总览（实测，原始日志入库）

| 套件 | 数量 | 结果 | 耗时 | 原始日志 |
|---|---|---|---|---|
| 全量回归（discover 全部 tests/test_*.py） | **622** | **OK（0 失败 0 错误 0 跳过）** | 202.498s | docs/test_logs/full_regression_0.1.8-R3.log |
| R3 新增专项 tests/test_tp001r3.py | **52** | **OK** | 16.173s | docs/test_logs/special_0.1.8-R3.log |
| compileall（taskpilot/tests/main.py） | — | 干净无告警 | — | 全量日志头部 COMPILE_OK |

- 基线：R2 全量 570 项全过；R3 新增 52 项 → 622 项，**旧测试零删除**，仅按书面豁免做最小调整（docs/测试豁免记录_TP-API-001-R3.md：状态映射 2 处断言按权威语义重写＋sxjob 重试夹具 3 处＋hnwb 节流夹具 1 处，安全断言全部保留）。
- 执行命令（cwd＝仓库根）：
  - 全量：`python -X utf8 -m unittest discover -s tests -p "test_*.py" -v`（环境变量 QT_QPA_PLATFORM=offscreen、NO_PROXY/no_proxy=127.0.0.1,localhost）
  - 专项：`python -X utf8 -m unittest tests.test_tp001r3 -v`
  - 编译：`python -X utf8 -m compileall -q taskpilot tests main.py`

## 二、R3 新增专项覆盖（52 项，tests/test_tp001r3.py）

| 组 | 项数 | 覆盖（任务书条款） |
|---|---|---|
| SanitizePayloadTests | 10 | §2 多层 dict/list 混合嵌套、大小写/驼峰/下划线变体、别名、空值、超长字符串截断（>8000）、超深嵌套占位（>64）、白名单最小化（未知键整层丢弃、白名单优先于个人启发式、凭据绝对剔除）、不改入参、前后对照合成样例 |
| SanitizeTextTests | 5 | §2 异常/日志文本：JSON 整体解析递归脱敏、键值对打码、裸手机号/邮箱/证件/IPv4 打码、超长截断（>4000） |
| TimezoneTests | 7 | §3 Z/offset/naive/空值/非法输入规则；UTC/Asia/Shanghai/America/Los_Angeles 三种系统时区模拟下结果一致（TZ 子进程验证，不依赖本机时区） |
| StatusMappingR3Tests | 5 | §4 数字 1~7 逐个＋字符串数字＋未知 99/None/空串 fail closed＋字符串状态透传 |
| StatusRegressionGuardTests | 5 | §4 回退跳变：completed/cancelled 终态不复活、paused→pending 允许、sending 不打断、stopped→completed 允许 |
| SxjobThrottleTests | 9 | §5 429 重试成功、Retry-After 尊重、Retry-After 超上限放弃、5xx 指数退避、超时重试、重试耗尽计数抛错、AUTH 不重试、FORMAT 不重试、错误文本不泄露 Key |
| SxjobPaginationGuardTests | 10 | §5 正常多页、间隔可配、offset 回显不前进报错、整页重复检测、跨页重复 ID 去重、total 变化告警、空列表、max_records 保护、中途失败部分进度不标成功、两平台限流隔离 |

## 三、旧测试回归重点（全部原样或按豁免通过后实测）

- 双平台隔离/独立配置/去重前缀/群映射分平台（R2 用户 8 条要求）——全过。
- 单节点 wxid 精确匹配零回退、发送禁用、模拟≠真实标注——全过。
- R2 递归凭据脱敏断言（嵌套删键/tuple→list/大小写/不改入参/「已移除凭据类字段」文案/to_wxids 保留）——全过。
- 模拟 HTTP 桩服务、同步去重分页状态故障注入、发送安全（TP-015 遗留守卫）——全过。
- UI offscreen 测试（页面加载/弹框/worker 信号）——全过。

## 四、真实验证与模拟测试的边界（不冒充）

- 本报告全部数字来自**本地桩服务与合成数据**测试；不构成真实平台联调证据。
- hnwb 真实只读取证（任务书 §6）**未执行**：旧 Key 已暴露禁用，等待用户提供轮换后的新 Key（详见已知问题文档）。
- sxjob 真实 /job/list 仅在 R2 阶段用当时 Key 验证过；R3 未做任何真实请求（旧 Key 禁复用）。
- 真实企微发送保持禁用；不宣称 exactly-once。

## 五、关联文档

- docs/递归脱敏设计说明_TP-API-001-R3.md
- docs/脱敏前后对照样例_TP-API-001-R3.md（全合成数据）
- docs/时区统一设计说明_TP-API-001-R3.md
- docs/状态映射核对说明_TP-API-001-R3.md
- docs/分页节流设计说明_TP-API-001-R3.md
- docs/服务接口兼容说明_TP-API-001-R3.md（与 TP-UI-003 并行协作）
- docs/测试豁免记录_TP-API-001-R3.md