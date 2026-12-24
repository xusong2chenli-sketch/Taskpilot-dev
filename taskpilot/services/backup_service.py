"""TP-OPS-001 数据库备份与恢复（总路线 §89-92）。

设计原则：
- 一致性快照：用 SQLite 原生 backup API（src.backup(dst)），避免直接复制
  正在写入的 .db 造成撕裂；备份期间源库继续写入不影响已完成的快照。
- 完整性可验证：每份备份落盘后计算 SHA-256，写 backup_index.json 清单；
  恢复前强制校验（文件存在 + SHA 匹配 + PRAGMA quick_check）。
- fail closed：磁盘余量不足（< 库大小 + 下限）时拒绝备份，绝不产出半份文件；
  校验失败的备份禁止用于恢复。
- 历史不丢：prune 只删除超出保留数的旧备份"文件"，清单记录保留并标记
  status=pruned；恢复前对被覆盖的现库自动生成 pre_restore 安全副本。
- 敏感信息：清单只含文件名/大小/SHA/时间/结构版本，不含任何业务数据、
  密钥、wxid 或客户信息。

线程模型：备份/恢复为同步短操作，UI 侧仅在用户明确点击时调用；不在调度
热路径。所有异常向上抛 OpsError（携带脱敏原因），由调用方提示。
"""
import hashlib
import json
import logging
import os
import shutil
import sqlite3
from datetime import datetime

from ..config import DATA_DIR, DB_PATH
from ..time_utils import business_now

logger = logging.getLogger(__name__)

MANIFEST_NAME = "backup_index.json"
MIN_FREE_BYTES = 50 * 1024 * 1024          # 磁盘余量硬下限（50MB）
BACKUP_KEEP_DEFAULT = 10                     # 默认保留最近 N 份备份文件


class OpsError(Exception):
    """运维操作失败（原因已脱敏，可安全展示/记日志）。"""


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _now_str(dt=None):
    return (dt or business_now()).strftime("%Y-%m-%d %H:%M:%S")


def _stamp(dt=None):
    return (dt or business_now()).strftime("%Y%m%d_%H%M%S")


class BackupService:
    def __init__(self, db_path=None, backup_dir=None, clock=None):
        self.db_path = os.fspath(db_path or DB_PATH)
        self.backup_dir = str(backup_dir or (DATA_DIR / "backups"))
        self.clock = clock or business_now

    # ---- 磁盘余量（可注入以便测试）----
    def free_bytes(self, path=None):
        probe = path or self.backup_dir
        os.makedirs(probe, exist_ok=True)
        try:
            return shutil.disk_usage(probe).free
        except OSError as e:
            raise OpsError(f"无法读取磁盘空间信息：{e}") from e

    def _db_size(self):
        try:
            return os.path.getsize(self.db_path)
        except OSError as e:
            raise OpsError(f"数据库文件不可读：{self.db_path}") from e

    # ---- 备份 ----
    def create_backup(self, label="manual"):
        """创建一致性备份，返回备份记录 dict。磁盘不足或源库异常时抛 OpsError。"""
        if not os.path.exists(self.db_path):
            raise OpsError("数据库文件不存在，无法备份。")
        size = self._db_size()
        os.makedirs(self.backup_dir, exist_ok=True)
        free = self.free_bytes()
        if free < size + MIN_FREE_BYTES:
            raise OpsError(
                f"磁盘可用空间不足（需约 {_mb(size + MIN_FREE_BYTES)}MB，"
                f"实际 {_mb(free)}MB），已拒绝备份以避免损坏数据。")
        stamp = _stamp(self.clock())
        name = f"taskpilot_{stamp}_{label}.db"
        dest = os.path.join(self.backup_dir, name)
        try:
            src = sqlite3.connect(self.db_path, timeout=5.0)
            try:
                # 先备份到临时文件再原子改名，避免中断产生半份
                tmp = dest + ".part"
                dst = sqlite3.connect(tmp, timeout=5.0)
                try:
                    src.backup(dst)
                finally:
                    dst.close()
            finally:
                src.close()
            os.replace(tmp, dest)
        except OpsError:
            raise
        except sqlite3.Error as e:
            self._cleanup_partial(dest)
            raise OpsError(f"备份过程中数据库错误：{type(e).__name__}") from e
        digest = _sha256(dest)
        bsize = os.path.getsize(dest)
        rec = {
            "name": name, "file": os.path.basename(dest),
            "created_at": _now_str(self.clock()), "label": label,
            "sha256": digest, "size_bytes": bsize,
            "schema_version": self._user_version(dest),
            "source_size_bytes": size, "status": "ok",
        }
        entries = self._load_index()
        entries.append(rec)
        self._save_index(entries)
        logger.info("已创建备份 %s（%s bytes, schema v%s）",
                    name, bsize, rec["schema_version"])
        self.prune()  # 落盘后立即按保留数轮转
        return rec

    # ---- 校验 ----
    def verify_backup(self, name):
        """校验单份备份：文件存在 + SHA 匹配清单 + quick_check 通过。"""
        rec = self._find(name)
        path = self._path_of(rec)
        if rec.get("status") == "pruned" or not os.path.exists(path):
            return False, "备份文件不存在或已归档删除"
        try:
            if _sha256(path) != rec["sha256"]:
                return False, "SHA-256 与清单不符（文件可能被篡改或损坏）"
        except OSError as e:
            return False, f"备份文件不可读：{type(e).__name__}"
        ok, detail = self._quick_check(path)
        return ok, ("完整性校验通过" if ok else f"数据库损坏：{detail}")

    def _quick_check(self, path):
        try:
            conn = sqlite3.connect(path, timeout=5.0)
            try:
                row = conn.execute("PRAGMA quick_check").fetchone()
                val = (row[0] if row else None)
                return (val == "ok"), str(val)
            finally:
                conn.close()
        except sqlite3.Error as e:
            return False, type(e).__name__

    # ---- 恢复 ----
    def restore_backup(self, name, target=None):
        """从备份恢复到目标库（默认 self.db_path）。
        步骤：强制校验备份 → 若目标存在先做 pre_restore 安全副本 → 复制覆盖 →
        清理目标 -wal/-shm → 恢复后 quick_check。任一校验失败则拒绝，不改目标。"""
        ok, detail = self.verify_backup(name)
        if not ok:
            raise OpsError(f"备份未通过校验，禁止恢复：{detail}")
        rec = self._find(name)
        src_path = self._path_of(rec)
        target = target or self.db_path
        pre = None
        if os.path.exists(target):
            pre_rec = self._pre_restore_copy(target)
            pre = pre_rec["name"]
        try:
            shutil.copy2(src_path, target)
            for ext in ("-wal", "-shm"):
                p = target + ext
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
        except OSError as e:
            raise OpsError(f"恢复写入失败：{type(e).__name__}") from e
        ok2, d2 = self._quick_check(target)
        if not ok2:
            raise OpsError(f"恢复后完整性校验失败：{d2}（pre_restore 副本 {pre} 可回退）")
        logger.info("已从备份 %s 恢复至目标库（pre_restore=%s）", name, pre)
        return {"restored_from": rec["name"], "pre_restore_backup": pre,
                "verified": True}

    def _pre_restore_copy(self, target):
        stamp = _stamp(self.clock())
        name = f"taskpilot_{stamp}_pre_restore.db"
        dest = os.path.join(self.backup_dir, name)
        os.makedirs(self.backup_dir, exist_ok=True)
        try:
            src = sqlite3.connect(target, timeout=5.0)
            try:
                tmp = dest + ".part"
                dst = sqlite3.connect(tmp, timeout=5.0)
                try:
                    src.backup(dst)
                finally:
                    dst.close()
            finally:
                src.close()
            os.replace(tmp, dest)
        except sqlite3.Error as e:
            self._cleanup_partial(dest)
            raise OpsError(f"恢复前安全副本创建失败：{type(e).__name__}") from e
        entries = self._load_index()
        entries.append({
            "name": name, "file": name, "created_at": _now_str(self.clock()),
            "label": "pre_restore", "sha256": _sha256(dest),
            "size_bytes": os.path.getsize(dest),
            "schema_version": self._user_version(dest), "status": "ok",
        })
        self._save_index(entries)
        return {"name": name}

    # ---- 轮转 ----
    def prune(self, keep=BACKUP_KEEP_DEFAULT):
        """仅保留最近 keep 份"文件"，更旧的删除文件并在清单标记 pruned。
        返回删除的文件数。pre_restore/manual 与自动备份同权按时间轮转。"""
        entries = self._load_index()
        live = [e for e in entries if e.get("status") != "pruned"]
        live_sorted = sorted(live, key=lambda e: e.get("created_at", ""), reverse=True)
        to_prune = live_sorted[keep:]
        removed = 0
        for e in to_prune:
            path = self._path_of(e)
            try:
                if os.path.exists(path):
                    os.remove(path)
                e["status"] = "pruned"
                removed += 1
            except OSError:
                pass  # 删不掉就保留 ok 状态，下次再试，不丢记录
        if removed:
            self._save_index(entries)
        return removed

    # ---- 清单读写 ----
    def list_backups(self, include_pruned=False):
        entries = self._load_index()
        entries_sorted = sorted(entries, key=lambda e: e.get("created_at", ""), reverse=True)
        if include_pruned:
            return entries_sorted
        return [e for e in entries_sorted if e.get("status") != "pruned"]

    def _index_path(self):
        return os.path.join(self.backup_dir, MANIFEST_NAME)

    def _load_index(self):
        p = self._index_path()
        if not os.path.exists(p):
            return []
        try:
            with open(p, encoding="utf-8") as fh:
                data = json.loads(fh.read())
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            logger.warning("备份清单解析失败，按空清单处理")
            return []

    def _save_index(self, entries):
        os.makedirs(self.backup_dir, exist_ok=True)
        tmp = self._index_path() + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(entries, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self._index_path())

    def _find(self, name):
        for e in self._load_index():
            if e.get("name") == name:
                return e
        raise OpsError(f"清单中不存在备份：{name}")

    def _path_of(self, rec):
        return os.path.join(self.backup_dir, rec.get("file", rec["name"]))

    def _user_version(self, path):
        try:
            conn = sqlite3.connect(path, timeout=5.0)
            try:
                return int(conn.execute("PRAGMA user_version").fetchone()[0])
            finally:
                conn.close()
        except sqlite3.Error:
            return None

    def _cleanup_partial(self, dest):
        tmp = dest + ".part"
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _mb(n):
    return round(n / 1024 / 1024, 1)
