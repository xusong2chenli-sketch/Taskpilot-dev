"""TP-OPS-001 运维诊断与运行状态监控（总路线 §89-92）。

职责：
- collect_diagnostics：汇总脱敏运行诊断信息（环境/数据库/磁盘/日志/备份/调度），
  供运维面板展示与故障排查；输出不含密钥、wxid、客户信息。
- startup_self_check：应用启动自检（数据库可写、磁盘余量、日志可写、
  数据目录），返回告警列表，不阻断启动（除非数据库不可用——由入口另行处理）。
- check_integrity：对当前库跑 PRAGMA quick_check（只读诊断，不修复）。
- check_update_available：版本更新检查——更新服务器未上线，如实返回
  not_configured（fail closed，不伪造"已是最新"结论）。
- 日志查看支撑：list_log_files / read_log_tail（读取 logutil 滚动产物）。

线程模型：全部为只读或短操作，UI 线程可直接调用；不在调度热路径。
"""
import logging
import os
import shutil
import sqlite3
import sys
from datetime import datetime

from ..config import APP_VERSION, DATA_DIR, DB_PATH
from ..logutil import BACKUP_COUNT, MAX_BYTES
from ..time_utils import business_now_str
from .backup_service import _mb  # 仅复用 MB 格式化

LOG_DIR_NAME = "logs"
LOG_FILE_NAME = "taskpilot.log"

logger = logging.getLogger(__name__)

UPDATE_CHECK_STATE = "not_configured"  # 更新服务器未开发（见设置页禁用项说明）


def list_log_files():
    """返回 (日志文件列表, 日志目录)。按修改时间新→旧。"""
    log_dir = DATA_DIR / LOG_DIR_NAME
    if not log_dir.exists():
        return [], str(log_dir)
    files = []
    for name in os.listdir(log_dir):
        p = log_dir / name
        if p.is_file():
            st = p.stat()
            files.append({"name": name, "size_bytes": st.st_size,
                          "mtime": datetime.fromtimestamp(st.st_mtime)
                          .strftime("%Y-%m-%d %H:%M:%S")})
    files.sort(key=lambda f: f["mtime"], reverse=True)
    return files, str(log_dir)


def read_log_tail(lines=200, max_bytes=1_500_000):
    """读取主日志尾部（近似行数，上限 max_bytes，避免整文件载入）。
    返回 (文本, 说明)。日志本身已由 RedactingFilter 落盘前脱敏。"""
    log_path = DATA_DIR / LOG_DIR_NAME / "taskpilot.log"
    if not log_path.exists():
        return "", "日志文件尚未生成"
    try:
        size = log_path.stat().st_size
        with open(log_path, "rb") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
                f.readline()  # 丢弃可能不完整的首行
            data = f.read().decode("utf-8", errors="replace")
        tail = data.splitlines()[-lines:]
        note = (f"共约 {size} 字节，显示尾部 {len(tail)} 行"
                + ("（已按大小截断读取）" if size > max_bytes else ""))
        return "\n".join(tail), note
    except OSError as e:
        return "", f"日志读取失败：{type(e).__name__}"


def _db_connect(path):
    conn = sqlite3.connect(os.fspath(path), timeout=5.0)
    return conn


def check_integrity(db_path=None):
    """PRAGMA quick_check 只读诊断。返回 (ok, detail)。"""
    path = db_path or DB_PATH
    if not os.path.exists(path):
        return False, "数据库文件不存在"
    try:
        conn = _db_connect(path)
        try:
            row = conn.execute("PRAGMA quick_check").fetchone()
            val = row[0] if row else None
            return val == "ok", str(val)
        finally:
            conn.close()
    except sqlite3.Error as e:
        return False, f"数据库错误：{type(e).__name__}"


def startup_self_check(db_path=None, data_dir=None):
    """启动自检，返回告警列表（空 = 全部通过）。不抛异常、不阻断。"""
    warnings = []
    path = db_path or DB_PATH
    ddir = data_dir or DATA_DIR
    try:
        ddir.mkdir(parents=True, exist_ok=True)
        probe = ddir / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as e:
        warnings.append(f"数据目录不可写：{type(e).__name__}（运行状态可能无法持久化）")
    if os.path.exists(path):
        ok, detail = check_integrity(path)
        if not ok:
            warnings.append(f"数据库完整性 quick_check 未通过：{detail}（建议尽快从备份恢复）")
        try:
            conn = _db_connect(path)
            try:
                ver = conn.execute("PRAGMA user_version").fetchone()[0]
            finally:
                conn.close()
        except sqlite3.Error as e:
            warnings.append(f"数据库不可打开：{type(e).__name__}")
    try:
        usage = shutil.disk_usage(os.path.dirname(path) or ".")
        if usage.free < 50 * 1024 * 1024:
            warnings.append(f"磁盘可用空间不足（{_mb(usage.free)}MB < 50MB），"
                            "备份与日志轮转可能失败")
    except OSError:
        pass
    return warnings


def collect_diagnostics(repo=None, backup_service=None, scheduler_status=None):
    """汇总脱敏诊断报告 dict。各子项独立容错，坏一项不影响整体。"""
    diag = {
        "generated_at": business_now_str(),
        "app_version": APP_VERSION,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "db": {}, "disk": {}, "logs": {}, "backups": {},
        "scheduler": {}, "update": {"state": UPDATE_CHECK_STATE,
                                    "detail": "更新服务器未上线，暂不提供更新检查"
                                              "（非缺陷，功能未开发）"},
    }
    try:
        path = DB_PATH
        diag["db"]["path"] = str(path)
        diag["db"]["exists"] = os.path.exists(path)
        if diag["db"]["exists"]:
            diag["db"]["size_bytes"] = os.path.getsize(path)
            conn = _db_connect(path)
            try:
                diag["db"]["schema_version"] = int(
                    conn.execute("PRAGMA user_version").fetchone()[0])
                diag["db"]["counts"] = {
                    t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    for t in ("tasks", "notifications", "send_executions")
                }
                row = conn.execute("PRAGMA quick_check").fetchone()
                diag["db"]["quick_check"] = str(row[0] if row else None)
            finally:
                conn.close()
    except Exception as e:
        diag["db"]["error"] = type(e).__name__
    try:
        usage = shutil.disk_usage(DATA_DIR)
        diag["disk"] = {"total_mb": _mb(usage.total), "free_mb": _mb(usage.free)}
    except OSError as e:
        diag["disk"]["error"] = type(e).__name__
    try:
        files, log_dir = list_log_files()
        diag["logs"] = {"dir": log_dir,
                        "rotation": f"单文件 {MAX_BYTES} 字节 × 保留 {BACKUP_COUNT} 份",
                        "files": files[:10]}
    except Exception as e:
        diag["logs"]["error"] = type(e).__name__
    if backup_service is not None:
        try:
            items = backup_service.list_backups()
            newest = items[0] if items else None
            diag["backups"] = {"count": len(items),
                               "newest": ({"name": newest["name"],
                                           "created_at": newest["created_at"],
                                           "size_bytes": newest["size_bytes"],
                                           "sha256_prefix": newest["sha256"][:16]}
                                          if newest else None),
                               "dir": backup_service.backup_dir}
        except Exception as e:
            diag["backups"]["error"] = type(e).__name__
    if scheduler_status is not None:
        try:
            st = scheduler_status.get_status()
            sched = diag["scheduler"] = {}
            for k in ("is_paused", "pending_count", "sending_count",
                      "retry_wait_count", "simulated_count", "failed_count",
                      "needs_review_count", "last_run_at", "last_error"):
                if k in st:
                    sched[k] = st[k]
        except Exception as e:
            diag["scheduler"]["error"] = type(e).__name__
    return diag
