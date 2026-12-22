# 模拟功能与真实功能对照表（TP-API-001-R1 / 0.1.8-R1）

日期：2026-12-22 ｜ 原则：模拟≠真实，所有模拟能力明确标注，未实现项显示"未接入/待验证"。

| 能力 | 模拟平台（HttpMockApiAdapter / MockTaskAdapter） | 真实平台（RealApiAdapter / HnwbReadonlyClient） | 验证方式与状态 |
|---|---|---|---|
| HTTP 通信 | ✅ 独立服务 python -m mock_platform，真实 HTTP（urllib） | ✅ 代码实现（urllib，仅 GET） | 模拟：57 项专项全过；真实：84 项本地桩全过，**真实平台调用待 Key** |
| 鉴权 | X-API-Key 头（模拟服务自定义） | X-Api-Key 头（任务书给定；90002 业务码网关已实测） | 桩验证头注入/错Key拒绝；真实鉴权待验证 |
| 任务列表 | /api/v1/tasks（page/page_size/updated_since） | /wxb-task/list（limit/offset/order） | 桩验证分页聚合/空列表/坏记录不丢批；**真实分页语义待验证** |
| 增量同步 | ✅ supports_incremental=True，游标推进 | ❌ supports_incremental=False（不宣称支持，游标不推进） | 模拟增量 5 项专项；真实增量语义待 OpenAPI |
| 任务详情 | /api/v1/tasks/{id}（模拟） | /wxb-task/detail?id= | 桩验证；**messages 真实样例未取得（阻塞）** |
| 职位信息 | 无模拟职位接口（不伪造）；JobInfo simulated=True 仅限明确标注的模拟源 | /job/info | 桩验证解析/缺失/失败拒绝；**真实字段待验证** |
| 职位消息生成 | ✅ 统一 JobInfo/模板（simulated=True 标注） | ✅ 同一套服务（simulated=False） | 单/多/缺ID/不存在/失败/模板 8 类专项全过（桩数据） |
| 职位详情链接 | — | /job/{id} 网页格式（首页实测可开）；/pages/jobs/detail 小程序路径 verified=False | 网页格式公开探测已验证；小程序参数/环境**未验证** |
| 外部群列表/标签 | ❌ 模拟平台无此接口（UI 提示仅真实平台提供，不伪造） | /qwb/group-list、/qwb/group-label/list＋本地缓存 | 桩验证解析/缓存持久化/坏结构拒绝；真实待验证 |
| 群映射 | TaskGroupService（外部群名→实际群名，人工） | GroupMappingService（chat_id→实际群名，人工，零自动关联） | 专项断言拉取不自动生成映射；单节点规则零回退 |
| 连接测试 | test_mock_connection（/health 真实 HTTP） | test_real_connection（limit=1 只读探测；成功→connected_verified 唯一升级入口） | 桩验证成功升级/90002 失败不升级/未配置零请求 |
| Key 存储 | 明文（模拟 Key 无真实风险，UI 仍掩码） | **DPAPI 加密**（当前用户范围）；失败回退明文＋key_encrypted=False 明示风险 | DPAPI 往返/损坏密文/落盘无明文专项全过（win32 实测） |
| 外部状态映射 | 五态保守映射（既有） | 同一 EXTERNAL_TO_LOCAL；未知→paused＋sync_error | 桩验证未知状态暂停/completed/cancelled 映射 |
| wxid 单节点规则 | 精确匹配，空/NULL/空格/不匹配拒绝 | **同一引擎同一规则，零回退** | 桩验证不匹配拒绝/空值三条拒绝 |
| 同步统计 | 十键 record_sync_result（既有） | 同一结构（simulated=False） | 全量回归覆盖 |
| 自动同步 | ✅ 30s 默认（5~3600） | ✅ 同一调度（只读拉取） | 既有专项＋回归 |
| 真实企微发送 | ❌ 禁用（模拟发送标注"成功（模拟）"） | ❌ **禁用**（TP-015 发送安全未验收，不宣称 exactly-once） | 发送安全 54 项零回退 |
| 写操作（创建/修改/删除/回填） | 模拟服务有（标注"模拟专用"） | ❌ **客户端仅 GET，无写路径**；桩对非 GET 一律 405 | 专项断言全程仅 GET |
| 故障注入 | 11 种（模拟服务） | 桩 9 种（401/403/429/500/90002/未知业务码/坏JSON/非dict/挂起超时） | 错误矩阵专项全过 |
| UI 模式标注 | 常驻横幅"本地模拟平台，不是真实业务平台" | real 模式文案"真实平台只读，本阶段不发送"；同步结果标"[真实只读同步]" | UI 回归全过 |

## 未完成/待验证汇总（不得冒充已完成）

1. 真实平台任何带 Key 调用（任务列表/详情/群/标签/职位）——阻塞于用户提供 OpenAPI JSON＋只读 Key。
2. messages 真实脱敏样例与职位 ID 字段实证。
3. /job/info 参数名与字段全集核对。
4. /pages/jobs/detail 小程序访问方式/参数/登录态。
5. 真实分页 limit/offset/order 语义。
6. 真实企微发送与 exactly-once（后续发送安全验收）。