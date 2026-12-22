# 脱敏前后对照样例 — TP-API-001-R3（0.1.8-R3）

日期：2026-12-23
分支：feature/TP-API-001-R3-hardening
依据：docs/development_tasks/TP-API-001-R3.md §2（统一递归脱敏）

> **重要声明：本文档所有"脱敏前"数据均为虚构合成样例**（人名、手机号、邮箱、证件号、IP、密钥全部编造），仅用于演示脱敏规则，不含任何真实平台数据、真实密钥或个人信息。合成样例与 tests/test_tp001r3.py 中 SanitizePayloadTests / SanitizeTextTests 的断言口径一致。

## 一、规则速览

| 层次 | 函数 | 行为 |
|---|---|---|
| 凭据兜底 | `redact_credentials(obj)` | 仅递归移除凭据类键（api_key/token/password/secret/authorization/cookie 及别名），归一化匹配，任意深度 dict/list 覆盖；tuple→list；不改入参 |
| 入库/缓存/展示 | `sanitize_payload(obj)` | 递归移除凭据＋个人类键（姓名变体/手机/电话/邮箱/证件/地址/IP/微信企微标识）；业务键保留 |
| 未知结构最小化 | `sanitize_payload(obj, keep_keys=白名单)` | 任何深度未知键一律丢弃；白名单命中且非凭据的键优先于个人启发式（如 sxjob address=工作地点）；凭据绝对剔除 |
| 自由文本 | `sanitize_text(text)` | JSON 整体解析后递归脱敏；敏感键值对打码 `[已脱敏]`；裸手机号/邮箱/证件号/IPv4 打码；超 4000 字符截断 |
| 异常出口 | `safe_error_text(exc)` | `类型名: 消息` 经 sanitize_text |

键名归一化：小写＋去下划线/连字符/空白（`API_KEY`/`ApiKey`/`api-key` → `apikey`）。
保护边界：超 64 层嵌套 → `[已省略：嵌套超过安全深度，最小化保存]`；单字符串超 8000 字符截断加 `…[已截断：原长 N]`。

**业务必需字段取舍（不剔除）**：`wxid` / `to_wxids` / `chat_id`（单节点精确匹配与人工群映射依赖）；裸 `name`（职位名/群名）；`title`、`message`、`messages`。个人姓名由 `contact_name`/`real_name`/`owner_name` 等带语义变体覆盖。依据见 docs/递归脱敏设计说明_TP-API-001-R3.md。

## 二、结构脱敏对照（sanitize_payload，非白名单模式）

### 样例 1：多层混合嵌套＋大小写/驼峰/下划线变体＋数组

脱敏前（合成）：

```json
{
  "id": "9001",
  "title": "合成职位A",
  "wxid": "wxid_demo_node",
  "to_wxids": ["wrDemoChatA", "wrDemoChatB"],
  "API_KEY": "FAKE-KEY-0001",
  "Authorization": "Bearer FAKE-TOKEN-0001",
  "contactName": "张合成",
  "contact_mobile": "13800000001",
  "nested": {
    "list": [
      {"Email": "demo@example.com", "ip_address": "203.0.113.9",
       "access_token": "FAKE-AT-0001", "remark": "业务备注保留"},
      {"id_card": "110101199001011234", "owner_name": "李合成",
       "salary": "8k-12k"}
    ],
    "cookie": "FAKE-SESSION-0001"
  }
}
```

脱敏后（实测口径）：

```json
{
  "id": "9001",
  "title": "合成职位A",
  "wxid": "wxid_demo_node",
  "to_wxids": ["wrDemoChatA", "wrDemoChatB"],
  "nested": {
    "list": [
      {"remark": "业务备注保留"},
      {"salary": "8k-12k"}
    ]
  }
}
```

要点：凭据（API_KEY/Authorization/access_token/cookie）与个人字段（contactName/contact_mobile/Email/ip_address/id_card/owner_name）在**任意深度、数组内字典**中全部剔除；业务键（id/title/wxid/to_wxids/remark/salary）保留；容器键本身保留（空 dict/list 不删壳）。

### 样例 2：sxjob 白名单模式（未知结构最小化保存）

白名单 `SXJOB_JOB_KEEP_KEYS = {id, title, name, company_name, salary_display, salary_low, salary_high, address, content, job_detail_url, is_validated, expired_status_code, created_at, updated_at}`。

脱敏前（合成，含未知嵌套结构）：

```json
{
  "id": 8001,
  "title": "合成职位B",
  "company_name": "合成公司",
  "salary_display": "6k-9k",
  "address": "合肥·合成区（工作地点，业务字段）",
  "contact_name": "王合成",
  "contact_mobile": "13800000002",
  "ip": "203.0.113.10",
  "token": "FAKE-KEY-0002",
  "extra_unknown": {"nested": {"anything": "未知结构一律丢弃"}},
  "created_at": "2026-12-23T08:00:00Z"
}
```

脱敏后（实测口径）：

```json
{
  "id": 8001,
  "title": "合成职位B",
  "company_name": "合成公司",
  "salary_display": "6k-9k",
  "address": "合肥·合成区（工作地点，业务字段）",
  "created_at": "2026-12-23T08:00:00Z"
}
```

要点：`address` 命中白名单且非凭据 → **优先于个人启发式保留**（sxjob 语义是工作地点）；`contact_name`/`contact_mobile`/`ip` 不在白名单 → 丢弃；`token` 即使被误加入白名单也绝对剔除；未知容器 `extra_unknown` **整层丢弃**（fail closed 最小化保存，不保留空壳）。

### 样例 3：群缓存（group_mapping_service 白名单）

脱敏前（合成）：`{"id": 7, "chat_id": "wrDemoChatA", "name": "合成求职群", "owner": "wxid_fake_owner", "owner_name": "赵合成", "total": 120, "labelList": [{"id": 1, "name": "合成标签"}]}`

脱敏后：`{"id": 7, "chat_id": "wrDemoChatA", "name": "合成求职群", "total": 120, "labelList": [{"id": 1, "name": "合成标签"}]}`

要点：`owner`/`owner_name`（群主个人标识）剔除；`name`（群名）与 `chat_id`（映射必需）保留。历史缓存经 get_config 读出时同样清洗。UI 群主列固定显示「已脱敏」。

### 样例 4：空值与超长输入（恶意构造防护）

- `{"mobile": null, "email": "", "token": null}` → `{}`（空值敏感键同样剔除，不因值为空而放行键名）。
- 70 层嵌套 dict → 第 65 层起替换为 `"[已省略：嵌套超过安全深度，最小化保存]"`，不栈溢出。
- 12000 字符业务字符串 → 前 8000 字符＋`…[已截断：原长 12000]`。
- 入参不被修改（所有函数返回新结构；旧测试 RedactionTests「不改入参」断言继续通过）。

## 三、文本脱敏对照（sanitize_text，异常/日志/错误详情出口）

| # | 脱敏前（合成） | 脱敏后 |
|---|---|---|
| 1 | `请求失败 "token": "FAKE-KEY-0003" 请检查` | `请求失败 "token": [已脱敏] 请检查` |
| 2 | `api_key=FAKE-KEY-0004&offset=0` | `api_key= [已脱敏]&offset=0` |
| 3 | `联系人手机 13800000003 邮箱 demo2@example.com` | `联系人手机 [手机号已脱敏] 邮箱 [邮箱已脱敏]` |
| 4 | `证件 110101199001011234 来源IP 203.0.113.11` | `证件 [证件号已脱敏] 来源IP [IP已脱敏]` |
| 5 | `{"code":422,"msg":"密钥验证失败","api_key":"FAKE-KEY-0005"}` | `{"code": 422, "msg": "密钥验证失败"}`（JSON 整体解析递归脱敏） |
| 6 | 9000 字符错误详情 | 前 4000 字符＋`…[已截断：原长 9000]` |

要点：键值对打码保留原键名与分隔符（便于诊断），仅值替换；非敏感键（offset/code/msg）不动；`safe_error_text` 在 workers 异常信号、record_sync_result、sync_now error_text、两适配器 HTTP/业务错误详情等出口统一接线。

## 四、接线位置清单（快照/缓存/日志全链路）

| 位置 | 处理 |
|---|---|
| sync_service._redacted_raw | sanitize_payload（保留「已移除凭据类字段」说明文案） |
| sync_service.redact_sensitive | 委托 redact_credentials（R2 兼容导出） |
| real_api_adapter._combine_detail / _map_record | detail_raw/messages_raw/remark/raw 全 sanitize_payload；messages JSON 字符串先解析再脱敏再序列化 |
| sxjob strip_personal_fields | sanitize_payload 白名单（样例 2） |
| group_mapping_service._normalize_group / get_config | 群缓存白名单清洗（样例 3） |
| job_info_service.map_job_info | raw=redact_credentials（凭据兜底） |
| workers.py 三处异常信号 / api_config_service.record_sync_result / sync_now error_text | sanitize_text / safe_error_text |

## 五、验证

- 专项：tests/test_tp001r3.py（SanitizePayloadTests 10 项＋SanitizeTextTests 5 项，含多层混合嵌套/变体/别名/空值/超长/白名单/不改入参/前后对照）。
- 回归：tests/test_real_api_tp001r1.py / test_real_api_tp001r2.py 全部脱敏断言（含「已移除凭据类字段」文案、to_wxids 保留、顶层凭据剔除）原样通过。
- 全量回归原始日志见 docs/test_logs/（0.1.8-R3）。