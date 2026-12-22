# PR 材料：TP-015 发送安全与可靠性加固（0.1.5）

- 源分支：`feature/TP-015-send-safety`（HEAD = 07147cd33eaac8de1b870cd2bdfd73c58f9edbaa，含本材料文档提交）
- 目标分支：`develop`（= 6a2b38f26af179822875f8852060b91d252512b2，tag v0.1.4）
- 创建入口：https://github.com/xusong2chenli-sketch/Taskpilot-dev/compare/develop...feature/TP-015-send-safety
- 任务编号：TP-015；版本：0.1.5 开发测试版；基准 Commit：416a998b98e615aae3d445cf7daaac724c08a5e4
- **main 不动**：审核通过才合并 develop；发布时再合 main + 附注 Tag v0.1.5 + ZIP。

## PR 标题
TP-015 feat: 0.1.5 发送安全与可靠性加固（发送授权租约/needs_review 人工核验/幂等基础/v4 迁移）

## PR 描述（可直接粘贴）

### 任务内容（对应任务书 P0×4 + P1×2）
1. P0 统一发送授权：authorize 单事务（修改锁检查→节点快照 wxid+version→精确匹配→唯一执行记录→租约）；发送完成释放；异常/崩溃安全恢复。节点修改三段式（抢锁→等在途排空默认10s→超时转核验→条件写新配置 version+1+清扫+删锁）。消除 0.1.4 GuardedSender 残余竞态；修改期间禁新发送；旧节点任务不得在新节点执行。
2. P0 needs_review：超时恢复/发送器异常/修改等待超时一律转 needs_review（非 failed、不被调度领取、不自动重发）；人工确认已发送→simulated、确认未发送→pending（保留 retry_count）；原因必填+二次确认+核验日志（时间/动作/原因/结果）。
3. P0 幂等基础：send_executions UNIQUE(task_id,attempt)+在途部分唯一索引；idempotency_key=external_task_id#attempt；send_logs 增 execution_id/external_task_id；状态/记录/日志同事务；IdempotentSenderAdapter ABC 接口设计（端到端 exactly-once 未实现，如实声明）。
4. P0 节点修改安全：不删历史任务与日志；不匹配未完成任务清扫 failed 记原因；sending 与终态不动。
5. P1 核验 GUI：主窗口"待核验任务"；ReviewDialog 8 列+3 操作+刷新/关闭；ExecutionLogDialog 9 列执行记录+5 列核验记录。
6. P1 回归：旧 145 项全保留（4 处断言书面豁免改写），新增 37 项专项。

### 提交清单（完整 Commit ID，每项功能独立提交）
| Commit | 说明 |
|---|---|
| a8680908686bf1efdcc5984ef1c76156987ec254 | feat(db): v4迁移新增发送执行记录/租约/核验日志表与幂等唯一约束 |
| 7ef729969122defaba64f692f6d8f95f7189c526 | feat(send): 统一发送授权租约与节点修改并发协调，超时不确定转needs_review |
| 63c0bf7a23f31e065d2ea93109934d8f78b24a65 | feat(review): needs_review人工核验服务，确认已发送/未发送事务化流转并写核验日志 |
| 9049c4a3f44d0755b05314f7038343a92630fbf3 | feat(ui): 待核验任务管理界面（8列信息+二次确认+原因必填+执行记录查看） |
| 430c6750d5a48852234d775284d91aaff954a761 | test(reliability): 0.1.5发送安全专项测试37项 |
| 328078de7ad989fb7e0ca606d0099ea9b601f323 | build(docs): 版本收口 0.1.5 与交付文档 |
| 07147cd33eaac8de1b870cd2bdfd73c58f9edbaa | docs(pr): TP-015 合并请求材料 |

### 文件清单
代码+测试 13 文件（+1817/-118，9 修改 4 新增，无删除）；文档收口 10 文件（+829/-128）。逐文件明细见 `docs/文件修改清单_0.1.5.md`。

### 真实测试结果
- `python -X utf8 -m unittest discover -s tests -v` → **Ran 182 tests — OK（0 失败/0 错误/0 跳过）**；收口后复跑 34.959s 再次 OK。
- `python -m compileall -q taskpilot tests main.py` → 通过。
- windows 原生平台冒烟：标题"TaskPilot - 开发测试版 0.1.5"、正常关闭（SMOKE OK）。
- 完整原始日志：`docs/测试日志_0.1.5.md`（182 项逐条）；豁免表与未验证项：`docs/测试报告_0.1.5.md`。
- ZIP 解压复验：见测试报告补记。

### 已知风险
- 端到端 exactly-once 未实现（本地幂等基础+needs_review 兜底）；真实发送"已发出未记录"窗口仍需人工核验。
- 节点修改在途等待默认 10 秒，真实发送耗时更长时需调大，否则在途转核验增加人工量。
- GUI 人工桌面交互未验证（offscreen+原生冒烟通过）；真实企微/真实 API 能力不存在。
- 旧程序对 v4 库拒绝打开（有意保护）；升级前建议备份数据库。
- 本轮仍全部模拟发送，不连接外部平台；授权规则未改。

### 审核要点建议
send_authorization.authorize 事务边界与锁顺序；change_node 三段式异常路径（finally 删锁）；recover_stale 一律 needs_review 的四条不被领取路径；ReviewService 条件 UPDATE 并发唯一性；v4 迁移幂等与回填仅补空。