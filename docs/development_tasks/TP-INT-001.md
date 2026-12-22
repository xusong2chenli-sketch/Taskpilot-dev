# TP-INT-001：R3 API 与 0.1.9 工作台集成修正

- 目标：TaskPilot 0.1.9-INT1（集成候选版）
- 集成分支：`feature/TP-INT-001-r3-ui003-integration`
- 基准 UI Commit：`cb04d97405c4f03c92734bda9a1f9ea79e0b7d73`
- 待集成 API 分支：`feature/TP-API-001-R3-hardening`
- API 基准 HEAD：`e55b7934c3299045e48f7111e723c0e420381e63`
- UI 基准 HEAD：`cb04d97405c4f03c92734bda9a1f9ea79e0b7d73`
- 本任务只做集成、兼容修正和验收，不改 main/develop，不 force push，不宣称真实 API 已联通。

## 1. 开始前检查
1. 检查上述两个分支最新 HEAD；若发生变化，以最新提交为准并记录，不回退、不覆盖。
2. 检查工作区干净、当前分支正确；先在本集成分支工作。
3. 将 API R3 合入本集成分支（merge commit，保留两条历史）；若有冲突逐项分析，禁止用整目录覆盖解决冲突。
4. 不要把集成分支反向合入 API/UI 原分支，等待独立审核。

## 2. 必须修复的问题
### P1：工作台业务日期统一
- `taskpilot/services/workbench_service.py` 的 `get_stats()` 与 `get_system_states()` 当前使用 `datetime.now()`，改用 R3 `business_now_str()` 或同一明确的 Asia/Shanghai 日期来源。
- 检查 UI 其他日期口径、测试夹具（包括 TODAY）是否依赖系统本地时区；业务逻辑使用固定 Asia/Shanghai。
- 添加测试：在 UTC、Asia/Shanghai、America/Los_Angeles 系统时区模拟下，工作台今日统计日期和业务日期一致。
- 不得改变 SQLite 既有 naive 时间存储格式或造成历史数据时移。

### P1：hnwb 状态映射文档一致性
- 代码 `REAL_STATUS_MAP[1]` 当前为 `paused`；状态映射核对说明也为 paused；交付报告摘要却写“1 创建中→pending”。
- 以代码和正式映射说明为准，修正交付报告、用户说明、对照表等所有冲突描述；或若有充分证据要改代码，必须先同步所有文档和测试并说明依据。不得留下互相矛盾的口径。
- 逐项复核 1—7 状态：3/7 外部在途不得变成本地可调度任务；4/5/6 终态不得复活；未知状态 fail closed。

### P1：共享服务接口集成核对
- 对照 `docs/服务接口兼容说明_TP-API-001-R3.md` 和 `docs/服务接口说明_TP-UI-003.md`，核对构造参数、返回字段、错误语义。
- UI 工作台平台状态、统计、任务详情、账簿、运行事件、同步控制均不得使用假数据。
- 核对暂停/继续/停止按钮是否调用真实服务；不支持的操作必须禁用并说明，不能只改变按钮外观。
- 真实企微发送、授权仍未实现，UI 必须继续明确显示模拟/未接入。

## 3. 回归与专项测试
1. 完整运行 `python -X utf8 -m unittest discover -s tests -p "test_*.py" -v`。
2. 运行 compileall。
3. 增加集成专项：R3 API 服务与 UI WorkbenchService 同时加载；双平台配置互不影响；Key 不出现在 UI/日志/导出；时区一致；状态映射；空库四卡全零；任务筛选与详情账簿；needs_review 不出现快捷重发；模拟发送明确标注。
4. 测试失败不得删测、跳过、降低断言；确需调整旧夹具须逐项记录理由。
5. 在可用 Windows 环境启动 GUI，提供真实运行截图；演示数据必须标注虚构，不得当作真实平台连通证明。

## 4. 真实平台验证边界
- hnwb 新 Key 尚未通过安全渠道配置时，不执行真实联调；不得使用已暴露旧 Key，不得要求用户在聊天明文发送 Key。
- sxjob R2 曾验证的 `GET /job/list` 只能标记为历史真实只读验证；R3 本次未真实请求，不得写成本次已验证。
- 所有真实 API 探测只允许只读 GET/HEAD；禁止任何写操作、发送、回填。
- 本集成任务通过不等于 hnwb 真实链路验收通过。

## 5. 交付要求
- 完整源码、合并记录、冲突处理说明、文件修改清单。
- API/UI 集成测试报告、全量测试原始日志、compileall 日志。
- Windows 工作台截图（空状态、任务详情、双平台状态、需人工核验、模拟模式、窄窗）。
- 开发版 ZIP、文件数、字节数、SHA256、全新目录解压与启动冒烟结果。
- 已知问题和未实现功能清单。
- 提交后报告最新 HEAD；不合并 main/develop，等待独立审核。

## 6. 安全与禁止事项
- 不提交 API Key、密码、个人敏感报文或未脱敏截图。
- DPAPI/凭据保护失败必须 fail closed，不得明文降级。
- 不宣称 exactly-once，不绕过单节点 wxid、群映射、发送授权、needs_review 保护。
- 不做真实企微发送，不做授权服务器，不擅自扩展 sxjob 未取证接口。
