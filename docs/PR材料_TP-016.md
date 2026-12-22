# PR 材料：TP-016 外部平台任务同步基础模块与 API 任务群配置（0.1.6）

> **状态：审核草稿。未经复审不得合并。**
> 基线 0.1.5.1（feature/TP-015-send-safety）**尚未通过审核、未合并 develop**；本 PR 基于该功能分支继续增量开发，不改变其待审状态。

## 一、分支与基线

| 项 | 值 |
|---|---|
| 功能分支 | `feature/TP-016-api-sync-foundation` |
| 创建基线 | feature/TP-015-send-safety HEAD = `9b0095487477fdea1b084e17da86203a38b9751e`（0.1.5.1） |
| 目标集成分支 | `develop`（当前 = `6a2b38f26af179822875f8852060b91d252512b2`，本轮未动） |
| main | 未动（= `6a2b38f26af179822875f8852060b91d252512b2`） |
| 历史标签 | v0.1.4 = `71055d759e89ea61a97d22a868ff18d4032214ce`，完好未动 |
| 远程 | https://github.com/xusong2chenli-sketch/Taskpilot-dev.git |

## 二、本轮新增 Commit 清单（完整 ID）

| Commit | 说明 |
|---|---|
| `6010b532c56d00a9fe7710154182bb160b0f5fc7` | feat(sync): v6迁移+外部任务标准对象+API配置服务（TP-016 §3/§4/§10） |
| `e49eed3e3a3e7e038ae8931bd587ff0ce3851466` | feat(task-group): API任务群配置服务，原始群名保留与映射预留（TP-016 §5） |
| `00b4dea1326d107045dea64c6fdfe7ae19c13cbe` | feat(sync): 同步引擎七项统计与外部状态映射框架（TP-016 §4/§6/§7/§8） |
| `a1dd425289259caa7b1398ae8afc81662585ff5c` | feat(ui): 外部平台配置/任务群对话框/自动同步与任务展示（TP-016 §3/§5/§6/§9） |
| `da48871be9b6e4db0f34344e13677de27ab51fe3` | test(sync): TP-016专项测试74项+迁移版本断言适配（TP-016 §11） |
| （收口提交） | build(docs): 版本收口 0.1.6 与交付文档——完整 ID 以远程分支最新 HEAD 为准 |

不强制推送、不删除已有提交、不修改 main/develop。

## 三、变更摘要

- **数据库 v5→v6（只增不改不删）**：tasks 增 6 列（title/external_status/external_created_at/external_updated_at/synced_at/sync_error）；新表 task_external_meta（外部十字段快照+脱敏原始报文摘要，external_task_id UNIQUE）、sync_status_logs（状态变化日志）+索引；app_settings 补播 api_config/api_task_group_config 默认键（空库与升级库一致）。历史任务/发送日志/执行记录/核验记录/租约零删改；迁移幂等、失败回滚。
- **API 配置模块**（services/api_config_service.py 新建）：Base URL 校验、Key 密码形式+掩码（不进日志/异常/GUI 明文）、本地持久化重启保留、可修改可清空、Key 为空禁止真实同步、"测试连接"永远明确提示尚未配置真实接口（不伪造成功）。**加密存储未实现，仅预留 Windows 凭据方案，文档已明确标注。**
- **同步引擎**（sync_service.py 扩展）：七项统计（获取/新增/重复跳过/wxid不匹配/wxid为空/格式错误/失败）；单条失败不丢批；整批异常不清空本地任务；节点修改期间整批安全拒绝；重复导入去重；外部状态变化经映射层处理；非 detailed 模式严格兼容旧四键返回。
- **外部状态映射框架**（services/external_status_service.py 新建）：pending/paused/stopped/completed/cancelled 五态映射；paused/stopped/cancelled 仅对非 sending 任务落库（新本地状态不被调度领取）；sending 中收到停止/暂停一律转 needs_review 遵守既有发送保护；未知状态不执行（置 paused+记异常）；状态变化写 sync_status_logs（来源/时间/前后状态）。
- **API 任务群配置**（services/task_group_service.py 新建）：默认群名可配/改/启停；导入保留外部原始群名；无映射规则不与企微群名自动等同；mappings 结构预留。
- **自动同步**：默认 30 秒（5～3600）、手动立即同步、暂停/恢复、进程内互斥防重复、QThread 不阻塞主界面、关闭安全停止、失败记错误不崩溃。
- **GUI**：外部平台配置对话框、API 任务群对话框、主任务表追加显示名称（API编号_任务标题）/外部任务ID/同步时间/外部状态 4 列（前 8 列不变）、按外部 ID 查询、同步提示含七项统计。
- **单节点 wxid 规则零回退**：空/NULL/纯空格/不匹配拒绝导入，发送前再校验，五层校验链与发送安全机制（授权/租约/心跳/fencing/needs_review/存活守卫）全部原样保留。

## 四、测试证据

- 全量：**Ran 273 tests in 54.958s OK**（core27/reliability37/stability17/gui20/node_rule44/send_safety54/api_sync74；0 失败/0 错误/0 跳过）。
- 专项：Ran 74 tests in 11.729s OK。
- compileall 通过；windows 原生冒烟通过（标题 0.1.6、12 列、两对话框、安全关闭）。
- 旧 199 项全保留；唯一适配：test_send_safety 迁移用例版本断言改引用 SCHEMA_VERSION 并增强 v6 列断言（书面豁免，见测试报告第三节）。
- 五类标注与原始日志：docs/测试报告_0.1.6.md、docs/测试日志_0.1.6.md。
- **全部同步验证为 MockTaskAdapter 模拟数据；无真实 API 请求、无真实企微发送。**

## 五、审核关注点

1. v6 迁移幂等与历史零丢失（MigrationV6Tests 5 项 + send_safety 既有用例）。
2. sending 中外部停止指令的保守处理（转 needs_review，不改库假装停止）。
3. API Key 明文存储限制（加密未实现，是否接受为阶段性状态）。
4. 旧四键兼容口径（skipped 不含 failed）是否符合集成预期。
5. 基线 0.1.5.1 未过审：本分支与 TP-015 分支的合并顺序需审核方裁定。

## 六、明确不在本轮范围（未实现、未宣称）

真实平台 API 对接/猜测接口、真实企微发送、鼠标键盘模拟发送新增、授权服务器、离线 7 天、防时间回拨、正式 EXE、多 wxid、端到端 exactly-once。