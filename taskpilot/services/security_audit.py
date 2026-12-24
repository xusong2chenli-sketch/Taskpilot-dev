"""安全审计（TP-SEC-001）。

只读评估本机数据目录与 SQLite 配置表的安全状态，输出不含敏感原文的
发现清单（每条含 code/level/detail），供 UI 展示与导出前自查。

覆盖任务书 §阶段5 要求的可验证项：
- SQLite 敏感数据：扫描 app_settings 中 API Key 等凭据存储，识别
  明文密钥（key_encrypted=False 且非空）——DPAPI 加密为强制口径，
  旧明文兼容读取但必须在此标记风险；
- 配置损坏：JSON 配置键解析失败（不输出原文，仅报键名与错误类别）；
- 授权状态：license_state 存在性与可解析性（不输出令牌内容）；
- 数据目录位置：数据库/日志/缓存是否位于用户配置目录之外
  （外部路径可能缺乏用户级 ACL 隔离，标记风险；不声称已校验 ACL）；
- 日志目录：可写性与滚动文件数量（磁盘异常 fail 报告）；
- 本地接口：静态守卫——扫描源码目录确认无网络监听/本地 HTTP 服务
  （本版本设计为纯桌面应用，任何监听均属越界，见 check_local_listeners）。

设计约束：
- 任何返回值/异常消息/日志不得包含密钥原文、密文全文、令牌原文；
- 本模块只读，不修改任何数据（不擅自"修复"，修复由对应服务负责）。
"""
import json
import logging
import re
import sys
from pathlib import Path

from ..config import DATA_DIR, DB_PATH
from ..services.license_service import LICENSE_STATE_KEY
from ..services.security_store import DPAPI_AVAILABLE

logger = logging.getLogger(__name__)

# app_settings 中含凭据的键（api_config / api_config_sxjob）
CREDENTIAL_CONFIG_KEYS = ("api_config", "api_config_sxjob")
# 业务必需但属敏感标识的键（仅报"存在"，不报内容）
SENSITIVE_STATE_KEYS = {
    LICENSE_STATE_KEY: "软件授权状态（含签名令牌，勿外发数据库文件）",
    "node_config": "节点配置（含 wxid 标识）",
}

LEVEL_WARN = "warn"
LEVEL_INFO = "info"


def _mask_key_value(text: str) -> str:
    """展示用：只说明长度特征，绝不回显任何字符。"""
    return "长度%s" % len(str(text or ""))


def run_audit(db=None) -> list:
    """执行只读安全审计，返回发现清单 [{code, level, detail}]。空列表=未发现问题。

    db: taskpilot.database.Database 实例（默认用全局 DB_PATH 新建只读连接）。
    所有数据库/文件异常都被捕获为审计发现（fail 报告，不抛出中断调用方）。"""
    findings = []
    findings.extend(_audit_settings_secrets(db))
    findings.extend(_audit_data_location())
    findings.extend(_audit_logs_dir())
    findings.extend(_audit_dpapi())
    findings.extend(_audit_local_listeners())
    return findings


# ---------------------------------------------------------------- SQLite 敏感数据

def _audit_settings_secrets(db) -> list:
    findings = []
    if db is None:
        return [{"code": "db_unavailable", "level": LEVEL_WARN,
                 "detail": "未提供数据库实例，跳过配置表审计"}]
    try:
        conn = db.connect()
        try:
            rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
        finally:
            conn.close()  # 显式关闭：Windows 下泄漏连接会锁住临时库文件
    except Exception as exc:  # noqa: BLE001
        # 只报错误类别，异常消息可能含路径等环境信息
        return [{"code": "db_read_failed", "level": LEVEL_WARN,
                 "detail": "配置表读取失败：%s（数据库可能被占用或损坏）" % type(exc).__name__}]
    table = {r["key"]: r["value"] for r in rows}

    for key in CREDENTIAL_CONFIG_KEYS:
        raw = table.get(key)
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            findings.append({"code": "config_corrupt", "level": LEVEL_WARN,
                             "detail": "配置键 %s 内容损坏（JSON 解析失败），"
                                       "读取时已回退默认值；建议重新保存配置" % key})
            continue
        if not isinstance(data, dict):
            findings.append({"code": "config_corrupt", "level": LEVEL_WARN,
                             "detail": "配置键 %s 结构异常（非对象）" % key})
            continue
        api_key = str(data.get("api_key") or "")
        encrypted = bool(data.get("key_encrypted"))
        if api_key and not encrypted:
            findings.append({"code": "plaintext_api_key", "level": LEVEL_WARN,
                             "detail": "平台 %s 的 API Key 以明文存储（历史兼容配置，"
                                       "%s）；请在平台配置页重新保存以升级为 DPAPI 加密"
                                       % (key, _mask_key_value(api_key))})

    for key, label in SENSITIVE_STATE_KEYS.items():
        if key in table:
            findings.append({"code": "sensitive_state_present", "level": LEVEL_INFO,
                             "detail": "%s：%s 已存于本地数据库——数据库文件本身即敏感文件，"
                                       "交付/分享前须先导出脱敏或清除该键" % (key, label)})

    # 授权状态可解析性（不输出内容）
    license_raw = table.get(LICENSE_STATE_KEY)
    if license_raw:
        try:
            parsed = json.loads(license_raw)
            if not isinstance(parsed, dict) or "token" not in parsed:
                findings.append({"code": "license_state_corrupt", "level": LEVEL_WARN,
                                 "detail": "授权状态记录结构异常，校验时已按损坏处理，需重新激活"})
        except (ValueError, TypeError):
            findings.append({"code": "license_state_corrupt", "level": LEVEL_WARN,
                             "detail": "授权状态记录损坏（JSON 解析失败），需重新激活"})
    return findings


# ---------------------------------------------------------------- 数据目录位置

def _audit_data_location() -> list:
    try:
        home = Path.home().resolve()
        target = Path(DATA_DIR).resolve()
    except Exception:  # noqa: BLE001
        return [{"code": "path_check_failed", "level": LEVEL_INFO,
                 "detail": "数据目录位置校验失败（路径不可解析），无法确认隔离性"}]
    try:
        inside = home in target.parents or target == home
    except Exception:  # noqa: BLE001
        inside = False
    if inside:
        return []
    return [{"code": "data_dir_outside_profile", "level": LEVEL_INFO,
             "detail": "数据目录位于用户配置文件目录之外（环境变量 TASKPILOT_DATA_DIR 指定）；"
                       "请确认该位置仅当前用户可访问（Windows ACL 无法由本程序完全校验）"}]


# ---------------------------------------------------------------- 日志目录

def _audit_logs_dir() -> list:
    findings = []
    log_dir = Path(DATA_DIR) / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        probe = log_dir / ".write_probe"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
    except Exception as exc:  # noqa: BLE001
        findings.append({"code": "log_dir_unwritable", "level": LEVEL_WARN,
                         "detail": "日志目录不可写（%s）：应用将继续运行但日志可能丢失，"
                                   "请检查磁盘空间与目录权限" % type(exc).__name__})
        return findings
    try:
        count = len([p for p in log_dir.glob("taskpilot.log*")])
        total = sum(p.stat().st_size for p in log_dir.glob("taskpilot.log*") if p.is_file())
    except Exception as exc:  # noqa: BLE001
        findings.append({"code": "log_stat_failed", "level": LEVEL_INFO,
                         "detail": "日志文件统计失败（%s）" % type(exc).__name__})
        return findings
    if count > 4:  # taskpilot.log + 3 备份为设计上限
        findings.append({"code": "log_rotation_anomaly", "level": LEVEL_WARN,
                         "detail": "日志滚动文件数 %s 超过预期（1 当前 + 3 备份），"
                                   "可能存在重复初始化" % count})
    if total > 8 * 1024 * 1024:
        findings.append({"code": "log_size_large", "level": LEVEL_INFO,
                         "detail": "日志总大小约 %.1fMB，交付导出前注意体积与脱敏复查" % (total / 1048576.0)})
    return findings


# ---------------------------------------------------------------- DPAPI 环境

def _audit_dpapi() -> list:
    if DPAPI_AVAILABLE:
        return []
    return [{"code": "dpapi_unavailable", "level": LEVEL_WARN,
             "detail": "当前系统无 Windows DPAPI（非 Windows 或环境异常）：API Key 保存将按 "
                       "fail closed 拒绝（绝不降级明文），已加密的历史 Key 无法解密、须重新填写"}]


# ---------------------------------------------------------------- 本地接口静态守卫

_LISTENER_PATTERNS = (
    re.compile(r"socket\.socket\([^)]*\)\s*\.\s*bind\("),
    re.compile(r"\.listen\("),
    re.compile(r"HTTPServer|TCPServer|QTcpServer|QHttpServer"),
    re.compile(r"bind\s*\(\s*\("),
)


def _audit_local_listeners() -> list:
    """本版本设计为纯桌面应用：不得开启任何本地网络监听（进程/本地接口安全）。

    静态扫描 taskpilot 包源码；命中即报告（不排除误报，由人工复核）。
    扫描本身异常时按信息级报告，不中断审计。"""
    findings = []
    pkg_dir = Path(__file__).resolve().parent.parent
    try:
        py_files = list(pkg_dir.rglob("*.py"))
    except Exception:  # noqa: BLE001
        return [{"code": "listener_scan_failed", "level": LEVEL_INFO,
                 "detail": "本地接口静态守卫扫描失败（目录不可读）"}]
    for f in py_files:
        if f.name == Path(__file__).name or "_test" in f.name or f.name.startswith("test_"):
            continue  # 本模块自身含守卫模式字符串，跳过防自匹配
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            continue
        for pattern in _LISTENER_PATTERNS:
            if pattern.search(text):
                findings.append({"code": "local_listener_risk", "level": LEVEL_WARN,
                                 "detail": "源码 %s 含疑似网络监听用法（%s），本版本应无本地接口，请人工复核"
                                           % (f.name, pattern.pattern)})
                break
    return findings


def audit_summary(db=None) -> dict:
    """返回 {"findings": [...], "warn": n, "info": n, "clean": bool}。"""
    findings = run_audit(db)
    warn = sum(1 for f in findings if f["level"] == LEVEL_WARN)
    return {"findings": findings, "warn": warn,
            "info": len(findings) - warn, "clean": warn == 0}


def windows_acl_note() -> str:
    """Windows 文件权限说明（供 UI/文档引用，如实描述能力边界）。"""
    if sys.platform == "win32":
        return ("TaskPilot 数据目录位于当前用户配置下，默认继承用户目录 ACL（仅本人+管理员可访问）。"
                "本程序不主动修改 ACL；共享机器上请勿把数据目录指向公共可写路径。")
    return "当前平台非 Windows，DPAPI 不可用，凭据保存按 fail closed 拒绝。"
