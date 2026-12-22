# TaskPilot 项目状态
- 当前版本：0.1.4 开发测试版（**待 ChatGPT 第四次代码审核，未认定正式通过**）
- 基线：TaskPilot_开发测试版_0.1.3 完整源码（增量开发，未推倒重写，未删既有功能，未改授权规则）
- Python：3.11+（本轮测试实际执行环境 Python 3.14.6）
- UI：PySide6_Essentials 6.12.1 + shiboken6 6.12.1（技术栈未变）
- 数据库：SQLite，结构版本 **3**（v2→v3 为**纯 DML 迁移，无 DDL**；v0/v1 旧库逐级自动迁移，数据保留）
- API 接口版本：待外部平台资料确认（当前仅适配器接口 + 模拟数据源）

## 本轮实现（0.1.4，对应任务书八项 P0）
1. **P0-01 唯一节点配置**：新增 `services/node_service.py`（NodeService）；节点持久化于 `app_settings` 单键 `node_config`（JSON：wxid/state/configured_at），一次 UPSERT 原子写入；configure 用条件 UPDATE 防并发重复配置；state ∈ unconfigured/configured/pending_confirm；禁止停用当前节点、禁止新增第二节点、pending 期间拒绝一切配置写操作（仅放行确认）。重启后配置有效（T16 测试）。
2. **P0-02 历史多账号迁移**：`_migrate_2_to_3` 三分支——0 条→未配置；1 条→自动迁移为节点（保留 wxid/名称/备注，写迁移日志）；多条→待确认（不擅选、不删除、暂停执行，用户单选确认后恢复，其余账号置停用档案保留）。幂等（键已存在不覆盖）；全新空库补播 unconfigured；迁移失败触发器注入测试验证全回滚、历史任务/日志零丢失。变更日志键 `node_change_log`（时间/前后 wxid/操作/结果，无凭据）。
3. **P0-03 同步严格过滤**：import_tasks 逐条 strip 后精确全等匹配；空/NULL/纯空格拒绝；未配置/待确认不导入可执行任务。统计恒含 `inserted/skipped/skipped_wxid_mismatch/skipped_wxid_empty`，detailed 另含 `failed/errors/simulated`；不匹配任务不计为成功导入。仍用 MockTaskAdapter，未虚构外部 API。
4. **P0-04 服务层防绕过**：TaskService.add/update 校验节点 wxid（手动创建同规则），不匹配/为空/未配置一律中文错误拒绝；update 的 sending 保护检查仍在最前。repository 数据层保持纯净（多进程认领 fixture 依赖），防线在服务层+调度+发送守卫（T08/T17 测试）。
5. **P0-05 调度再校验**：run_due 入口节点门控（未配置/待确认返回 []，不依赖 UI）；认领后 send 前 validate_task_wxid + match_for_task 再验；不满足不调 sender.send、finalize failed 记明确原因（retry_increment=False，不无限循环）。**删除 0.1.3 空 wxid 兼容放行分支**；match_for_task 空 wxid 改拒绝。原子认领/重试/日志事务/多进程防重全部保留（回归测试通过）。
6. **P0-06 发送最后守卫**：sender.py 新增 GuardedSender(inner, node_service) 包装器，send 前再验节点匹配，拒绝返回 SendResult(False, "[发送守卫拒绝] …", retryable=False)；生产组装（MainWindow 与 scheduler 默认）均为 GuardedSender(MockWeComSender())；直调守卫同样被拒（T18 测试）。发送仍为模拟。
7. **P0-07 单节点界面**：NodeConfigDialog/NodeEditDialog 替代 AccountDialog/AccountEditDialog；显示当前节点 wxid/状态/配置时间/说明/修改入口；无新增第二节点按钮；未配置/待确认明显提示（启动弹窗+状态栏三态文案）；修改二次确认；待确认历史账号单选表；档案六列两态显示保留；蓝白中文不变。
8. **P0-08 节点修改安全**：change_node 单事务写配置+变更日志，随后单条条件 UPDATE 清扫：`status IN('pending','retry_wait') AND COALESCE(TRIM(wxid),'')!=新节点` → failed 记原因；**绝不触碰 sending 与已完成任务，不删除任何行**；并发安全测试验证 sending 不被改写。confirm_pending 同事务：选定账号→configured+其余 enabled=0+日志。

## 已真实实现（0.1.2/0.1.3 建立，本轮全部保留）
- **调度可靠性**：原子认领（单条条件 UPDATE + SQLite 写锁）；sending + claimed_at 凭据；终态与发送日志同事务；finalize 凭据校验；崩溃遗留 sending 超时恢复（默认 300 秒可配）；恢复状态+日志同事务原子化
- **失败重试**：retry_wait；retry_count/next_retry_at/last_error；线性退避 n×60 秒；上限可配（默认 3，0–10）；**max_retries 不含首次执行，总执行=1+n**；不可重试错误直接终态
- **并发导入原子去重**：ON CONFLICT(external_task_id) DO NOTHING；冲突计 skipped；IntegrityError 兜底
- **sending 保护**：数据层 update/delete 条件拒绝 + UI 双检查与保存前重读回填
- **多进程防重**：subprocess 独立进程认领实测（本轮回归再次通过）
- **后台执行**：QThread + worker moveToThread；队列信号回 GUI；busy 防重叠；停止标志+超时保护+重试收尾（上限 3 次），**绝不 terminate**
- **界面**：任务 CRUD、状态筛选、群名/wxid 搜索、发送日志查看（含 attempt）、同步与重试设置、运行状态提示；蓝白中文
- **数据库并发**：独立连接 + timeout=5s + busy_timeout=5000
- **迁移框架**：v0 先置 1 再逐级迁移；逐条 execute 事务原子；幂等可重跑；未来版本拒绝

## 保留的既有能力（0.1.0/0.1.1）
- 任务 CRUD、编辑保状态/来源/外部 ID、external_task_id 去重、时间校验归一
- 同步适配器抽象 + 错误分类 + MockTaskAdapter；手动/自动模拟同步（间隔可配）
- schema 版本化、幂等打开；连接事务上下文管理
- 统一滚动日志（不含消息正文与凭据）；模拟发送器明确标注
- wx_accounts 表保留为节点信息载体+历史档案（增改/启停/列表数据层能力保留，公开写入口由 NodeService 管控）

## 模拟实现（明确标注）
- 企业微信发送：MockWeComSender（外加 GuardedSender 节点守卫）——不操作真实企业微信、不真实发送
- 任务同步：MockTaskAdapter——不连接任何外部平台

## 占位功能
- 一机一码授权、离线 7 天、防时间回拨（LicenseService 接口骨架，本轮未改授权规则）

## 尚未实现
- 真实外部 API 同步（等待正式接口资料）
- 企业微信真实发送与真实账号识别
- 执行中任务的主动中断/超时取消（现为认领超时检测与恢复）
- EXE 与安装包

## 尚未验证
- **GUI 人工桌面交互**：offscreen 20 项自动化测试与 windows 平台冒烟已通过，但鼠标点击、真实模态对话框人工操作、渲染/DPI/字体效果未做人工验收
- 真实企微发送与真实 API（能力不存在，无从验证）
- 长时间运行稳定性（数小时级以上）

## 已知 Bug / 限制（摘要，详见 docs/已知问题与下一步建议_0.1.4.md）
- **at-least-once 语义**：发送成功后、终态提交前崩溃，恢复扫描会重发（模拟无害；接真实发送前必须幂等确认）
- **GuardedSender 校验后节点恰变更的残余竞态**：校验通过与实际发送之间节点被改的极小窗口（单机模拟可接受；清扫+认领复查兜底）
- **节点变更清扫为终态处理**：被清扫任务置 failed，改回原节点不会自动恢复，需手动新建
- 认领超时阈值须大于真实发送最大耗时；恢复扫描无法区分崩溃与缓慢执行
- created_at/updated_at（UTC）与 scheduled_at（本地时间）两套时间语义并存（0.1.0 遗留）
- 关闭超时重试达上限后窗口保持不关闭并警告（保护性设计）
- 调度由 GUI 定时器触发，程序关闭即停止；多实例防重限于同一数据库文件

## 测试状态（真实执行）
- 全量：**145 项全部通过（0 失败/0 错误/0 跳过）**——test_core 27 + test_reliability 37 + test_stability 17 + test_gui 20 + test_node_rule 44（新增）
- 旧 98 项测试全部保留、不删除不跳过；与新规则根本矛盾的断言按书面豁免改写（详见测试报告豁免表），其余为数据适配
- compileall 通过；ZIP 解压复验通过；windows 平台冒烟通过
- 详见 `docs/测试报告_0.1.4.md`

## 下一步
1. **ChatGPT 第四次代码审核与测试（本轮交付的前提步骤，未审核不认定通过）**。
2. Windows 真实桌面人工验收：鼠标交互、模态对话框、渲染效果、长时间运行。
3. 用户提供外部平台 API 文档与脱敏鉴权样例，实现真实 TaskSourceAdapter。
4. 设计真实企微发送方案：幂等确认、执行中主动中断、真实账号识别。
5. 授权服务器与客户端校验开发。