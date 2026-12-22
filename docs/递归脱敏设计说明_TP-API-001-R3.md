# 递归脱敏设计说明（TP-API-001-R3 §2，P0）

版本：0.1.8-R3 ｜ 分支：feature/TP-API-001-R3-hardening ｜ 基准：1a16933（R2 交付）
统一实现模块：`taskpilot/security_utils.py`（新增）
专项测试：`tests/test_tp001r3.py`（SanitizePayloadTests / SanitizeTextTests）
合成对照样例：`docs/脱敏前后对照样例_TP-API-001-R3.md`（全部虚构数据，无真实报文）

## 1. R2 缺陷与修复目标

R2 的 `strip_personal_fields`（sxjob）只剔除**最外层**个人字段；`redact_sensitive`
只覆盖凭据类且键名精确匹配。嵌套 dict、数组中的 dict、大小写/驼峰变体键均可绕过。
R3 按任务书 §2 建立**统一递归脱敏**：任意深度 dict/list/tuple 全覆盖，键名归一化
匹配，个人字段与凭据字段分层处理，未知结构最小化保存，异常/HTTP 响应体/日志/
测试输出同样脱敏。

## 2. 分层设计

| 函数 | 剔除范围 | 用途 |
|---|---|---|
| `redact_credentials(obj)` | 仅凭据类（递归、归一化） | 快照兜底；兼容 R2 `redact_sensitive` 语义（`sync_service.redact_sensitive` 委托本函数，函数名与导出保留） |
| `sanitize_payload(obj)` | 凭据＋个人类（递归、归一化） | 入库/缓存/展示前的统一清洗 |
| `sanitize_payload(obj, keep_keys=…)` | 白名单模式：未知键任意深度全丢弃 | 未知结构最小化保存（fail closed） |
| `sanitize_text(text)` | JSON 整体解析递归＋键值对打码＋裸值打码＋截断 | 异常消息/HTTP 错误详情/调试日志/测试输出 |
| `safe_error_text(exc)` | 同上（异常→文本） | workers/服务层错误出口统一包装 |

所有函数**不修改入参**（返回新结构/新字符串）；tuple 统一转 list（与 R2 行为兼容）。

### 2.1 键名归一化

`normalize_key`：字符串化→小写→去下划线/连字符/空白。
`ApiKey / API_KEY / api-key / api key → apikey`；`contactName → contactname`。
两套键集合同时保存含分隔符与去分隔符变体，归一化后精确匹配（不做子串模糊匹配，
避免误伤业务字段）。

### 2.2 凭据类键集合（CREDENTIAL_KEYS）

R2 六项（api_key/apikey/token/secret/password/authorization）基础上补：
cookie、access_token、refresh_token、secret_key、app_secret/appsecret、
client_secret、private_key、passwd、pwd、credential(s)、session_key/sessionkey。
**凭据绝对剔除：白名单模式也不能放行**（测试显式覆盖 keep_keys 含 api_key 仍剔除）。

### 2.3 个人类键集合（PERSONAL_KEYS）与业务键取舍

覆盖任务书列举类别：姓名/联系人（real_name/contact/contact_name/linkman/
username/nickname/full_name/owner_name 等）、手机/电话（mobile/phone/tel/
contact_mobile/phone_number 等）、邮箱、证件（id_card/cert_no/identity 等）、
地址（address/addr 等）、IP（ip/client_ip/remote_addr 等）、微信/企微个人标识
（wechat/weixin/wx/wechat_id/wx_number/qq/owner）。

**明确不剔除的业务必需键（取舍依据，任务书允许"最小化保存业务所需"）：**

| 键 | 保留原因 |
|---|---|
| `wxid` / `to_wxids` / `chat_id` | 单节点精确匹配与人工群映射的业务依据；剔除将导致引擎无法校验归属（R1 测试 test_to_wxids_not_auto_equated_in_sync 锁定 raw 中必须含 to_wxids）。这些是**群/节点标识**而非个人联系方式；个人微信标识（wechat/wx_number 等）仍剔除 |
| 裸 `name` | hnwb 群名、sxjob 职位名是业务字段；个人姓名由 owner_name/contact_name/real_name 等带语义变体覆盖。R2 初版曾把裸 name 列入，会误剔群名/职位名，已移出并在测试 test_personal_and_credential_coverage 中断言 name/title 保留 |
| `title` / `message` / `push_start_at` 等 | 任务标题/消息/调度时间为业务必需 |

### 2.4 白名单模式（未知结构最小化保存）

`keep_keys` 指定业务所需键集合时：
- 归一化后**不在白名单的键，任何深度一律丢弃**（含嵌套容器键本身——如 sxjob
  职位的未知 `nested` 字段整层丢弃，不猜测其业务含义）；
- **白名单命中且非凭据的键优先于个人类启发式**：sxjob `address`=工作地点、
  `name`=职位名是业务字段，白名单显式保留（测试 test_whitelist_minimization）；
- 凭据类在任何模式、任何深度绝对剔除。

现行白名单：
- sxjob 职位：`SXJOB_JOB_KEEP_KEYS`（id/title/name/company_name/salary_display/
  salary_low/salary_high/address/content/job_detail_url/is_validated/
  expired_status_code/created_at/updated_at）——依据第一阶段真实取证字段；
- 外部群缓存：id/chat_id/name/total/labelList/label_name/labels（owner/owner_name
  剔除；历史缓存读出时再清洗一次，兼容 R2 已落库数据）；
- 职位信息 raw：`redact_credentials`（hnwb /job/info 字段以 OpenAPI 为准，
  个人字段由 map_job_info 白名单字段映射天然不落 raw 之外）。

### 2.5 恶意输入防护

- 嵌套深度 > `MAX_DEPTH=64` → 占位文本"[已省略：嵌套超过安全深度，最小化保存]"
  （防栈溢出/解析炸弹）；
- 字符串长度 > `MAX_STRING_LEN=8000` → 截断＋"…[已截断：原长 N]"标记；
- 自由文本 > `MAX_TEXT_LEN=4000` → 截断＋标记（防日志炸弹）。

### 2.6 文本脱敏（sanitize_text）

1. 整体是 JSON（{ 或 [ 开头）→ 解析后 `sanitize_payload` 再序列化；
2. 键值对形态（`"key": "value"` / `key=value` / `key: value`，引号配对）→
   敏感键的值替换为 `[已脱敏]`，**保留原键名与分隔符**（正则命名组 sep 直接重建，
   修复 R2 阶段分隔符重建不可靠的问题）；
3. 裸值打码：手机号（1[3-9] 开头 11 位）/邮箱/18 位证件/IPv4 →
   `[手机号已脱敏]`/`[邮箱已脱敏]`/`[证件号已脱敏]`/`[IP已脱敏]`；
4. 超长截断。非字符串入参先转字符串；None → 空串。

## 3. 接线清单（全部出口）

| 位置 | 处理 |
|---|---|
| `sync_service.redact_sensitive` | 委托 `redact_credentials`（函数名/导出/SENSITIVE_KEYS 常量保留，旧测试六项断言全兼容） |
| `sync_service._redacted_raw` | `sanitize_payload(item)` 兜底；note 保留"已移除凭据类字段"文案（旧测试锁定） |
| `sync_service` 错误出口 | error_text/reason 经 `sanitize_text`（`_sanitized_reason` 辅助） |
| `real_api_adapter` | detail_raw/messages_raw/remark 透传/raw 全部 `sanitize_payload`；messages JSON 字符串先 loads→sanitize→dumps（`_sanitize_messages`），解析失败走 `sanitize_text`；HTTP/业务错误详情 `sanitize_text` |
| `sxjob_api_adapter.strip_personal_fields` | `sanitize_payload(raw, keep_keys=SXJOB_JOB_KEEP_KEYS)`；全部错误出口 `sanitize_text` |
| `group_mapping_service._normalize_group` | 白名单剔除 owner/owner_name；`get_config` 对历史缓存再清洗；群主列 UI 显示"已脱敏"（group_page.py） |
| `job_info_service.map_job_info` | raw=`redact_credentials(data)`（递归化，旧测试顶层断言兼容） |
| `workers.py` 三处异常出口 | `sanitize_text`（failed.emit / platforms[name]["error"]） |
| `api_config_service.record_sync_result` | last_sync_error 落库前 `sanitize_text` |

## 4. 测试覆盖（tests/test_tp001r3.py，52 项全过）

- 多层 dict/list/嵌套数组混合任意深度（凭据＋手机号全剔除、业务键保留）；
- 大小写/驼峰/下划线/连字符/空格别名归一化；
- 个人字段类别全覆盖（合成值）＋业务键不误剔（wxid/to_wxids/chat_id/name/title）；
- 白名单最小化（未知嵌套整层丢弃、白名单覆盖个人启发式、凭据白名单也不放行）；
- 空值/None/标量透传；超长字符串截断；超深嵌套占位；入参不被修改；
- R2 redact_sensitive 语义兼容（仅凭据、tuple→list、个人字段此层保留）；
- 文本脱敏：JSON 整体/键值对（冒号与等号、引号配对）/裸手机号/邮箱/证件/IP/
  超长截断/safe_error_text 异常包装。

旧测试不删除不放宽；R2 三处 sxjob 夹具与两处状态断言的最小调整见
`docs/测试豁免记录_TP-API-001-R3.md`。

## 5. 已知限制

- 键名匹配为归一化精确匹配，不做语义子串推断（如 `user_contact_info_blob`
  这类复合未知键在**非白名单模式**下保留）——入库主路径已用白名单模式兜底，
  未知结构最小化保存；自由文本路径另有裸值打码。
- 真实 hnwb 报文脱敏样例待轮换 Key 后取证补充（#19 阻塞项，不以合成样例冒充）。