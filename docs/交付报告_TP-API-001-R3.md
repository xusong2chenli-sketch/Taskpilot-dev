# TaskPilot 0.1.8-R3 交付报告（TP-API-001-R3）

- 交付日期：2026-12-23（Asia/Shanghai）
- 分支：`feature/TP-API-001-R3-hardening`
- 共同基准 Commit：`1a169337091c398ada581d8e2672aaa266e63e96`（R2 交付 HEAD）
- 分支起点：`36076ddff1bef037172736d81c68bd618e52c840`（docs(tasks): add TP-API-001-R3 hardening task）
- 版本号：`APP_VERSION = "0.1.8-R3"`；数据库 `SCHEMA_VERSION = 6`（零迁移）
- 与 TP-UI-003 并行开发，两分支独立提交，未合并 main/develop，未 force push，未打 Tag。

## 一、提交链（按序）

| Commit | 说明 |
| --- | --- |
| 524b1ac | feat(security)：R3 统一递归脱敏＋Asia/Shanghai 业务时区＋状态映射权威修订＋sxjob 分页节流退避（任务书 §2–§5） |
| acbd1de | test(r3)：新增 52 项专项测试＋旧测试书面豁免最小调整；版本号 0.1.8-R3 |
| d957234 | docs(r3)：四项设计说明＋脱敏对照样例＋服务接口兼容说明＋测试豁免记录＋测试报告（含原始日志）＋修改清单＋对照表＋已知问题 |
| （本报告提交） | docs(r3)：交付报告；最终 HEAD 以交付消息为准 |

## 二、任务书条目完成情况

| 任务书条目 | 状态 | 说明 |
| --- | --- | --- |
| §2 P0 统一递归脱敏 | ✅ 完成 | 新模块 `taskpilot/security_utils.py`：凭据＋个人敏感字段递归剔除、大小写/下划线/驼峰归一化、白名单最小化保存、深度/长度保护、文本脱敏；接入 sync_service / 两个 Adapter / 群缓存 / 职位服务 / workers / 错误落库出口。合成前后对照见《脱敏前后对照样例》。 |
| §3 P1 业务时区统一 | ✅ 完成 | 新模块 `taskpilot/time_utils.py`：业务时区固定 Asia/Shanghai（无 tzdata 时 +08:00 固定偏移回退，中国 1991 年起无夏令时，等效）；ISO8601/Z/offset/naive 规则明确；不依赖系统时区。UTC/Shanghai/LA 三种系统时区一致性测试通过。 |
| §4 P1 状态映射核对 | ✅ 完成（代码层） | 按用户提供的权威语义修订：1创建中→paused（状态待核验，非永久冻结；TP-INT-001 修正：本行原误写"1创建中→pending"，以代码 REAL_STATUS_MAP[1]="paused" 与《状态映射核对说明》为准）、2等待中→pending、3推送中→sending（引擎经 initial_local_status 落 paused 不可调度、不重发）、4已完成→completed、5已取消→cancelled、6已超时→stopped、7重推中→sending 同 3 策略；未知/null/无法识别→paused"状态待核验"。终态不入可发送队列；未绕过 wxid 校验/发送守卫/人工核验/防重复。1~7＋未知＋null＋字符串数字＋回退跳变测试全覆盖。映射依据见《状态映射核对说明》；真实平台核验属 §6，阻塞待 Key。 |
| §5 P1 sxjob 分页节流 | ✅ 完成 | 请求间隔可配置（安全默认）、429/Retry-After/5xx/超时指数退避＋抖动（有上限）、最大页数/最大记录数保护、offset 前进/重复页（整页序列判定）/空页/total 变化/重复 ID 校验、单页失败不标成功、部分进度可诊断、两平台限流隔离。自动化测试全覆盖（本地桩）。 |
| §6 hnwb 真实只读取证 | ⛔ 阻塞 | **等待用户提供轮换后的 hnwb 新 API Key。** 旧暴露密钥按任务书 §1 禁止复用；缺 Key 停止真实联调，不以 Stub 冒充。收到新 Key 后仅执行 GET 已知接口、最小必要数据、脱敏样例与映射核验。 |
| §7 回归兼容 | ✅ 完成 | 双平台架构/单节点规则/模拟隔离全部保留；共享 Service API 兼容性方案见《服务接口兼容说明》（含签名变更表、语义差异、UI-003 集成核对清单）。 |
| §8 交付物 | ✅ 本报告＋包内资料 | 见第四节清单。 |
| §9 禁止事项 | ✅ 遵守 | 无真实发送/写操作；未宣称 exactly-once；未做授权服务器；完成即停等待独立审核。 |

## 三、测试结果（以实际运行为准）

- **全量回归：622 项，全部通过（0 失败 / 0 错误 / 0 跳过），用时约 202.5s。**
  - 原始日志：`docs/test_logs/full_regression_0.1.8-R3.log`（已入 Git）。
  - 命令：`python -X utf8 -m unittest discover -s tests -p "test_*.py" -v`（QT_QPA_PLATFORM=offscreen，NO_PROXY 环回直连；基线 R2 为 570 项，R3 净增 52 项）。
- **R3 专项：52 项全部通过（约 16.2s）**，`docs/test_logs/special_0.1.8-R3.log`（已入 Git）。
- **compileall**：`python -m compileall -q taskpilot tests main.py` 无错误。
- 旧测试调整仅限书面豁免的最小夹具适配，详见《测试豁免记录_TP-API-001-R3.md》（5 条，含状态映射旧断言按权威语义修订、R1 list_interval 夹具、sxjob 重复页整页序列判定口径等），未删除、未放宽任何安全断言。

## 四、交付物清单（ZIP 内）

ZIP：`TaskPilot_开发测试版_0.1.8-R3.zip`（文件数、大小、SHA256 以交付消息实测为准；本报告入包，故不在文内写死校验值，避免自引用失效）。

1. 完整源码（git 跟踪文件，含 R3 全部改动，版本 0.1.8-R3）。
2. 新增模块：`taskpilot/security_utils.py`、`taskpilot/time_utils.py`；新增测试：`tests/test_tp001r3.py`（52 项）。
3. 设计说明四份：递归脱敏 / 时区统一 / 状态映射核对 / 分页节流（均 `_TP-API-001-R3.md` 后缀）。
4. 《脱敏前后对照样例_TP-API-001-R3.md》：全部合成数据，无真实个人信息。
5. 《服务接口兼容说明_TP-API-001-R3.md》：供 TP-UI-003 并行线核对的共享 Service API 兼容方案。
6. 《测试豁免记录》《测试报告》《文件修改清单》《模拟与真实功能对照表》《已知问题与下一步建议》。
7. 原始测试日志：`docs/test_logs/full_regression_0.1.8-R3.log`、`special_0.1.8-R3.log`。
8. Windows 界面截图 11 张：`docs/ui_screenshots_0.1.8-R3/`（不入 Git、随 ZIP 交付，沿用 R2 先例）：
   - 01/02 双平台同步配置页；03 群配置（群主列已脱敏）；04 sxjob 群配置；
   - 05 手动同步分平台结果弹框；06 hnwb 同步结果；07 任务管理（R3 状态映射＋平台来源列）；
   - 08 hnwb 任务详情（状态2等待中）；09 hnwb 职位消息预览；10 sxjob 任务详情（个人字段已脱敏）；11 工作台。
   - 截图基于本地只读桩数据（非真实平台联调），界面明确标注"模拟发送/未接入"，无密钥与真实个人信息。

## 五、验证口径声明

- **已验证（本地自动化＋桩）**：脱敏、时区、状态映射、节流分页的全部代码行为；双平台隔离；单节点 wxid 规则；全量回归。
- **未验证（明确标记）**：hnwb 真实平台状态枚举、messages 真实结构、push_start_at/delayed_time 真实语义、真实分页行为、/job/info 真实职位数据——均待 §6 取证（阻塞：轮换后新 Key）。
- 模拟测试结果不冒充真实 API 验证；Stub 通过不等于真实联调通过。

## 六、遗留与下一步

1. **§6 hnwb 真实只读取证（阻塞）**：请用户提供轮换后的 hnwb 新 API Key 及安全投放方式（建议本机环境变量 `TASKPILOT_HNWB_API_KEY`，不进 Git/日志/聊天明文）。旧暴露 Key 一律不再使用；本机遗留旧 sxjob Key 临时文件的删除与否待用户确认。
2. 状态 1（创建中）与 6（已超时）语义如与真实平台不符，取证后按证据修订映射并补测试。
3. 真实企微发送、TP-015 整改、授权服务、正式安装包仍在后续路线，本次未涉及。
4. 本交付完成后等待独立代码审核，不自行宣布验收通过；与 TP-UI-003 分支的整合顺序由维护者决定。