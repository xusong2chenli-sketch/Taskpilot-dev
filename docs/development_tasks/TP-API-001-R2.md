# TaskPilot 0.1.8-R2 开发与接口取证任务书

## TP-API-001-R2：双平台只读接口取证、真实任务链路整改

- 仓库：`xusong2chenli-sketch/Taskpilot-dev`
- 目标版本：`0.1.8-R2`
- 当前工作分支：`feature/TP-API-001-mock-platform-api`
- 编写时参考基准：`9e83a6b64016125c1dd0461964ef7dc829d5d588`（开始前必须重新确认远程 HEAD，不得回退覆盖更新提交）
- 文件位置：`docs/development_tasks/TP-API-001-R2.md`

> 本任务先做真实接口只读取证，再依据取证结果开发。不得猜测接口字段或把 Mock 结果冒充真实平台结果。

## 1. 双平台范围

### hnwb.net（已有 OpenAPI）
- OpenAPI：`https://www.hnwb.net/openapi/openapi.json`
- API 根地址：`https://www.hnwb.net/openapi`
- 鉴权头：`X-Api-Key`
- 已知只读接口：`GET /wxb-task/list`、`GET /wxb-task/detail?id=...`、`GET /qwb/group-list`、`GET /qwb/group-label/list`、`GET /job/info`。
- 任务列表不含 `messages`；详情接口才含 `messages`。不得从列表虚构 message 字段。
- `type=1` 群任务；`type=2` 客户任务。`to_wxids` 对群任务为逗号分隔外部群标识。
- 平台状态数字 1–7，须按 OpenAPI 描述明确映射，未知状态安全暂停。
- `pages/jobs/detail` 是页面路径，不是 API endpoint；页面参数未验证前不得宣称链接可用。

### sxjob.net（新增第二平台，接口资料未完整）
- 已知接口线索：`https://www.sxjob.net/openapi/job/list`
- 鉴权头名称：`x-api-key`（大小写按 HTTP header 语义处理，实际服务行为以测试为准）。
- HTTP 方法、参数、分页、响应结构、错误结构、职位详情接口、任务接口和群接口均待验证。
- 不得假设 sxjob 与 hnwb 使用相同 schema、职位 ID 命名空间或业务流程。
- 未取得证据前，只做接口取证和独立 Adapter/config 扩展点，不得宣称 sxjob 已接入。

## 2. 第一阶段：真实 API 只读取证（优先执行）

千问应先在本机/受控环境执行真实接口探测，并将脱敏结果写入报告。若缺少可用密钥，立即报告用户通过本机安全方式配置；不得向用户索要或在聊天/Git 中重复密钥。

### sxjob.net 探测
1. 使用用户提供的接口 URL，先确认是否可访问以及实际 HTTP 方法；已知线索为 `/openapi/job/list`，不要未经验证尝试写操作。
2. 只允许 GET/HEAD 等明确只读请求；不得 POST、PUT、PATCH、DELETE。
3. 使用请求头 `x-api-key` 从环境变量或操作系统凭据存储读取密钥。建议环境变量名 `TASKPILOT_SXJOB_API_KEY`；不得把密钥写入命令历史、源码、配置样例、日志或报告。
4. 先用最小请求探测。若必须参数缺失，记录服务返回的脱敏错误和所需参数提示，不要盲目枚举或高频试参。
5. 若成功，保存脱敏 JSON 样例、字段类型、分页信息、时间格式、状态值、总数/列表结构；记录请求时间、HTTP 状态码、耗时和响应字段，不保存密钥及个人敏感数据。
6. 如有 OpenAPI 文档链接或文档端点，从响应中确认后再读取；仅 GET，不猜文档 URL。
7. 通过小样本、低频率探测；设置合理超时，不做压力测试。

### hnwb.net 探测
1. 对照用户已提供的 OpenAPI JSON，不得再报告“没有 OpenAPI 文档”。
2. 使用请求头 `X-Api-Key` 从安全凭据读取密钥，不得放入 URL query。
3. 只读调用任务列表、单个任务详情、群列表、群标签、职位信息接口。
4. 获取至少一份脱敏任务列表响应和对应详情响应，特别保留 `messages` 的真实脱敏结构；若当前账号无可用任务，明确报告未取到样例，不得用自造样例替代。
5. `/job/info` 参数与响应字段必须从 OpenAPI 和真实脱敏响应双重核实。
6. 分页参数 limit/offset/order 只有在真实服务确认后才标记为已验证。

### 取证安全规则
- 两个平台只允许文档明确的只读 GET/HEAD 请求；严禁创建、修改、删除、回填、触发推送、发送消息等操作。
- 用户此前在聊天中暴露过 API Key，应视为已泄露并建议轮换。任务书、Git、ZIP、截图、日志不得包含任何真实密钥或密码。
- 对响应递归脱敏：顶层/嵌套字典/数组中的字典都要处理 token、api_key、secret、password、手机号、姓名及其他个人信息。
- 只保留开发所需的最小字段和虚构/脱敏 ID；不得把完整真实用户数据提交仓库。
- 认证失败、权限不足、请求参数不明时停止探测并报告，不得绕过鉴权。

## 3. 第二阶段：双平台架构

1. hnwb 与 sxjob 使用独立 Adapter、独立连接配置、独立密钥引用、独立同步状态和错误状态。
2. 各平台响应先转换为统一内部 DTO，再进入 SyncService/SQLite。
3. 任务唯一键至少包含 `(source_platform, external_task_id)`；职位 ID、群 ID 映射键同样必须包含平台命名空间。
4. 平台 A 故障不得阻断平台 B 同步，反之亦然。
5. UI 分别显示两个平台的连接状态、手动/自动同步、最近同步结果和错误。
6. API Key 只能放在平台要求的请求头中，不得拼入 URL。
7. Windows 使用 DPAPI/凭据管理器。安全存储不可用或失败时 fail closed，禁止静默明文降级；真实模式应被禁用并给出明确错误。
8. 保留现有独立 Mock HTTP API，Mock 与真实 Adapter 分离。

## 4. P0：hnwb 真实任务链路

1. `GET /wxb-task/list` 获取列表，再按任务 ID 调用 `GET /wxb-task/detail?id=...`。
2. 详情 `messages` 结构必须依据真实脱敏样例解析；没有样例时将解析器标记为未验证，无法识别则安全拒绝并说明原因。
3. 单条详情失败不得导致整批失败；记录任务 ID（可脱敏）、错误类型和批次统计。
4. 任务类型 `type=1` 才进入群任务流程；`type=2` 明确标记暂不支持，不能把客户数量误当群 ID。
5. 解析 `to_wxids` 中所有外部群 ID，通过带 hnwb 命名空间的人工映射转换为本机企微群名称。未映射时进入待映射状态，不得猜测或静默丢弃。
6. 多群目标必须完整保留，不能只取第一个。
7. 职位链路：任务详情 → messages 解析 → 职位 ID → `/job/info` → 职位信息 → 经验证的详情链接 → 消息预览。
8. `JobInfoService`、`JobMessageBuilder`、`JobDetailUrlBuilder`、`GroupMappingService` 必须真正接入业务服务和 UI，而非只有独立单元测试。
9. 任务数字状态 1–7、`push_start_at`、`delayed_time`、时区、分页必须按证据处理；未确认的 `delayed_time` 语义不得猜测。

## 5. sxjob 接口取证后的开发边界

1. 先交付 `sxjob_api_probe_report.md`，包含脱敏请求/响应样例、参数和字段表、分页/状态/时间规则、错误码及证据等级。
2. 只有确认真实 schema 后，才实现 sxjob Adapter 和统一 DTO 映射。
3. 若只确认职位列表接口，则本阶段只接入职位列表查询；不得把它误作任务同步接口。
4. 若职位详情、任务、群接口不存在或权限不足，明确列为未实现，不得复用 hnwb endpoint。
5. 为 sxjob 数据建立独立平台命名空间，避免与 hnwb 相同 ID 冲突。

## 6. UI 与数据安全

- 平台设置页分别配置 hnwb、sxjob；sxjob 未完成取证时显示“接口待验证/未接入”。
- 任务列表显示平台来源；平台同步互相隔离。
- 展示任务详情、职位信息、群映射状态和职位消息预览。
- 所有原始响应和异常递归脱敏；不得将原始敏感响应写入 SQLite 快照。
- 不允许 UI 掩码被描述为加密；不得有明文降级。

## 7. 测试

- hnwb 列表不含 messages、逐条详情请求、详情失败隔离、真实 messages 脱敏样例解析。
- type=1/type=2、多群 ID、群映射成功/缺失、多群完整性。
- 状态 1–7、时间字段、分页和时区。
- 职位 ID 提取、职位信息映射、详情链接规则、UI 消息预览。
- sxjob：基于真实探测样例的字段映射；无文档/无权限时验证安全停止和未接入状态。
- 两平台相同外部 ID 不冲突；一个 Adapter 失败不影响另一个。
- 递归脱敏、DPAPI 失败 fail-closed、单节点 wxid 规则回归。
- 原有 Mock HTTP API 和发送安全测试全量回归。
- Stub 测试必须忠实模拟真实 schema，不得添加真实 API 不存在的字段。

## 8. 本次不做

- 真实企业微信发送、鼠标键盘模拟发送。
- 授权服务器、一机一码、离线授权、正式 EXE。
- 未经文档确认的 sxjob 未知接口。
- 不得把模拟测试写成真实平台验证。

## 9. Git 与交付

1. 开发前确认最新远程 HEAD、工作区和分支；若与任务书基准不同，先报告并基于最新提交继续，不得 reset/force push。
2. 不修改 main/develop，不自行合并 PR。
3. 完成后提交功能分支并推送，检查 Git 历史中是否含密钥。
4. 交付 ZIP：`TaskPilot_开发测试版_0.1.8-R2.zip`，附 SHA256、大小、文件数、全新目录解压/启动验证。
5. 提供完整测试原始日志、OpenAPI 对照表、hnwb messages 脱敏样例、sxjob 取证报告、字段映射、群映射结果、UI 截图和未完成事项。
6. 明确区分真实接口已验证、Mock/Stub 验证、待验证和未实现。

## 10. 完成验收门槛

- hnwb 列表/详情组合、messages 解析、职位查询、群映射和 UI 预览有真实数据证据。
- sxjob 至少完成只读接口取证；只有证据充分的接口才可标记已接入。
- 双平台 Adapter、配置、命名空间和故障隔离成立。
- 敏感数据递归脱敏，密钥安全存储 fail closed。
- 单节点 wxid 与现有模拟 API 回归通过。
- ZIP 可在干净目录解压并启动。
- 完成后等待独立审核，不得自行宣布正式验收通过。