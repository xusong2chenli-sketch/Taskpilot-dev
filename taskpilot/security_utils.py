"""统一递归脱敏与文本安全化工具（TP-API-001-R3 P0，0.1.8-R3）。

任务书 §2：
- 统一递归脱敏/剔除函数，覆盖 dict、list、嵌套对象和数组（任意深度）；
- 键名大小写、下划线/驼峰归一化匹配；
- 个人字段（姓名/联系人/手机/电话/邮箱/证件/地址/IP/微信企微标识）与
  凭据字段（api_key/token/password/secret/authorization/cookie）全覆盖；
- 未知嵌套结构默认最小化保存（只保留业务所需字段＝白名单模式）；
- 异常信息、HTTP 响应体、调试日志、测试失败输出同样脱敏；
- 磁盘持久化的原始报文、缓存、测试快照均须安全（不允许仅 UI 掩码）。

分层设计：
- CREDENTIAL_KEYS：凭据类，redact_sensitive() 全量递归移除（快照兜底）；
- PERSONAL_KEYS：个人类，sanitize_payload() 全量递归移除（入库/缓存/展示）；
- sanitize_payload(obj, keep_keys=...)：白名单模式——指定业务所需键集合时，
  任何深度的未知键一律丢弃（fail closed 最小化保存）；keep_keys=None 时
  仅按敏感键集合剔除（保留其余业务字段）。
- sanitize_text()：自由文本（异常消息/日志/错误详情）安全化——JSON 结构
  解析后递归脱敏；键值对形式的凭据/个人字段打码；裸手机号/邮箱/证件号/
  IP 打码；超长输入截断（防日志炸弹）。

所有函数不修改入参（返回新结构/新字符串）。合成样例见
docs/脱敏前后对照样例_TP-API-001-R3.md 与 tests/test_tp001r3.py。
"""
import json
import re

# ---------------------------------------------------------------- 键集合

# 凭据类（R2 六项基础上补 cookie 与常见别名；归一化后精确匹配）
CREDENTIAL_KEYS = frozenset({
    "api_key", "apikey", "token", "secret", "password", "authorization",
    "cookie", "access_token", "refresh_token", "secret_key", "app_secret",
    "appsecret", "client_secret", "private_key", "passwd", "pwd",
    "credential", "credentials", "session_key", "sessionkey",
})

# 个人类（任务书 §2 列举 + 常见别名；归一化后精确匹配，避免误伤业务字段）
PERSONAL_KEYS = frozenset({
    # 姓名/联系人（注意：裸 "name" 不列入——hnwb/sxjob 的 name 是职位名/
    # 群名等业务必需字段；个人姓名由以下带语义变体覆盖，取舍依据见设计文档）
    "real_name", "realname", "contact", "contact_name", "contactname",
    "contact_person", "contactperson", "linkman", "username", "user_name",
    "owner_name", "ownername", "nickname", "nick_name", "full_name", "fullname",
    # 手机/电话
    "mobile", "phone", "telephone", "tel", "contact_mobile", "contact_phone",
    "mobile_phone", "phone_number", "phonenumber", "cellphone", "cell_phone",
    # 邮箱
    "email", "mail", "e_mail", "email_address",
    # 证件
    "id_card", "idcard", "id_number", "idnumber", "identity_card",
    "identity_number", "cert_no", "certno", "certificate_no", "id_no",
    "identity", "sfz",
    # 地址
    "address", "home_address", "contact_address", "addr",
    # IP
    "ip", "ip_address", "ipaddress", "client_ip", "clientip", "remote_ip",
    "remote_addr", "remoteaddr", "user_ip",
    # 微信/企微标识（注意：wxid / to_wxids / chat_id 是任务归属与群映射的
    # **业务必需字段**，不在剔除集合内——单节点精确匹配与人工映射依赖它们，
    # 取舍依据见 docs/递归脱敏设计说明_TP-API-001-R3.md）
    "wechat", "weixin", "wx", "wechat_id", "wechatid", "weixin_id",
    "wx_number", "wxnumber", "qq", "qq_number", "owner",
})


def normalize_key(key) -> str:
    """键名归一化：字符串化→小写→去下划线/连字符/空白。

    ApiKey / API_KEY / api-key / api key → apikey；contactName → contactname。
    先按含分隔符形态匹配，再按去分隔符形态匹配（两套集合都存了变体）。"""
    text = str(key).strip().lower()
    return re.sub(r"[\s_\-]+", "", text)


def _norm_set(keys) -> frozenset:
    return frozenset(normalize_key(k) for k in keys)


_CRED_NORM = _norm_set(CREDENTIAL_KEYS)
_PERSON_NORM = _norm_set(PERSONAL_KEYS)


def is_sensitive_key(key, include_personal: bool = True) -> bool:
    """键是否命中敏感集合（归一化匹配；include_personal=False 仅凭据）。"""
    norm = normalize_key(key)
    if norm in _CRED_NORM:
        return True
    return include_personal and norm in _PERSON_NORM


# ---------------------------------------------------------------- 结构递归

MAX_DEPTH = 64          # 超深嵌套 fail closed（防恶意构造栈溢出）
MAX_STRING_LEN = 8000   # 超长字符串截断（防日志/快照炸弹）
_DEPTH_PLACEHOLDER = "[已省略：嵌套超过安全深度，最小化保存]"


def sanitize_payload(obj, keep_keys=None, _depth: int = 0):
    """统一递归脱敏/剔除（dict/list/tuple/标量；返回新结构，不改入参）。

    keep_keys=None：剔除凭据＋个人敏感键（归一化匹配），其余业务字段保留；
    keep_keys= iterable：白名单模式——仅保留归一化后命中白名单且非敏感的键，
      未知嵌套键一律丢弃（任务书"未知结构最小化保存"）。白名单同样递归生效。
    超过 MAX_DEPTH 的嵌套替换为占位文本；超长字符串截断加标记。"""
    if _depth > MAX_DEPTH:
        return _DEPTH_PLACEHOLDER
    allow = _norm_set(keep_keys) if keep_keys is not None else None
    return _sanitize(obj, allow, _depth)


def _sanitize(obj, allow, depth):
    if depth > MAX_DEPTH:
        return _DEPTH_PLACEHOLDER
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            norm = normalize_key(k)
            if norm in _CRED_NORM:
                continue    # 凭据绝对剔除：白名单也不能放行
            if allow is not None:
                # 白名单模式：显式列出的业务键优先于个人类启发式
                # （如 sxjob address=工作地点、name=职位名），未知键全丢弃
                if norm not in allow:
                    continue
            elif norm in _PERSON_NORM:
                continue
            out[k] = _sanitize(v, allow, depth + 1)
        return out
    if isinstance(obj, (list, tuple)):
        return [_sanitize(v, allow, depth + 1) for v in obj]
    if isinstance(obj, str) and len(obj) > MAX_STRING_LEN:
        return obj[:MAX_STRING_LEN] + f"…[已截断：原长 {len(obj)}]"
    return obj


def redact_credentials(obj):
    """仅递归移除凭据类字段（R2 redact_sensitive 的强化实现）。

    键名归一化匹配（大小写/驼峰/下划线/连字符），任意深度 dict/list 覆盖；
    个人字段不在此层剔除（由 sanitize_payload 负责），保证既有快照兜底
    语义兼容。返回新结构，不改入参。"""
    if isinstance(obj, dict):
        return {k: redact_credentials(v) for k, v in obj.items()
                if normalize_key(k) not in _CRED_NORM}
    if isinstance(obj, (list, tuple)):
        return [redact_credentials(v) for v in obj]
    return obj


# ---------------------------------------------------------------- 文本安全化

# 键值对形态（JSON 片段/日志/异常详情）："key": "value" / key=value / key: value
_KV_PATTERN = re.compile(
    r"""(?P<q>["']?)(?P<key>[A-Za-z][A-Za-z0-9_\-]{1,40})(?P=q)\s*(?P<sep>[:=])\s*"""
    r"""(?:"(?P<v1>[^"]*)"|'(?P<v2>[^']*)'|(?P<v3>[^\s,;&"'}\]]+))""")

# 裸值形态（无键名上下文）：手机号/邮箱/证件号/IPv4
_BARE_PATTERNS = (
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "[手机号已脱敏]"),
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[邮箱已脱敏]"),
    (re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"), "[证件号已脱敏]"),
    (re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"), "[IP已脱敏]"),
)

MAX_TEXT_LEN = 4000


def sanitize_text(text) -> str:
    """自由文本脱敏（异常消息/HTTP 错误详情/调试日志/测试输出）。

    1) 整体是 JSON 结构 → 解析后 sanitize_payload 再序列化；
    2) 键值对形态的敏感键（凭据＋个人）→ 值替换为 [已脱敏]；
    3) 裸手机号/邮箱/证件号/IPv4 → 打码；
    4) 超长截断（MAX_TEXT_LEN）。不修改入参；非字符串转字符串处理。"""
    if text is None:
        return ""
    s = str(text)
    stripped = s.strip()
    if stripped[:1] in ("{", "["):
        try:
            parsed = json.loads(stripped)
        except (ValueError, TypeError):
            parsed = None
        if isinstance(parsed, (dict, list)):
            return json.dumps(sanitize_payload(parsed), ensure_ascii=False, default=str)

    def _kv_sub(m):
        key = m.group("key")
        if is_sensitive_key(key):
            quote = m.group("q") or ""
            return f"{quote}{key}{quote}{m.group('sep')} [已脱敏]"
        return m.group(0)

    s = _KV_PATTERN.sub(_kv_sub, s)
    for pattern, mask in _BARE_PATTERNS:
        s = pattern.sub(mask, s)
    if len(s) > MAX_TEXT_LEN:
        s = s[:MAX_TEXT_LEN] + f"…[已截断：原长 {len(s)}]"
    return s


def safe_error_text(exc) -> str:
    """异常 → 脱敏后的错误文本（异常消息可能回显服务端报文/键值）。"""
    return sanitize_text(f"{type(exc).__name__}: {exc}" if not isinstance(exc, str) else exc)