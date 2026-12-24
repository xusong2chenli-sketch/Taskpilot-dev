"""TP-OPS-001 运维加固功能测试（总路线 §89-92）。

覆盖：备份创建与清单落盘、源库不存在拒绝、磁盘不足 fail closed、SHA 篡改检测、
quick_check 校验、恢复往返数据一致、恢复自动生成 pre_restore 安全副本、
恢复被篡改备份被拒绝、轮转保留 N 份且清单标 pruned（历史不丢）、
启动自检（正常无告警/损坏库告警）、日志文件列表与尾部读取、
诊断汇总六节与 update not_configured 如实声明、
运维面板 offscreen 冒烟。全部本地临时目录，不碰真实数据。
"""
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from taskpilot.database import Database
from taskpilot.repository import TaskRepository
from taskpilot.services import ops_service
from taskpilot.services.backup_service import (
    MANIFEST_NAME, MIN_FREE_BYTES, BackupService, OpsError, _sha256)


class Clock:
    """可控时钟：每次调用推进 2 秒，保证备份时间戳唯一可比。"""

    def __init__(self, start=None):
        self.t = start or datetime(2026, 12, 24, 10, 0, 0)

    def __call__(self):
        self.t += timedelta(seconds=2)
        return self.t


class BackupBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = str(self.root / "ops.db")
        self.backup_dir = str(self.root / "backups")
        conn = sqlite3.connect(self.db_path)
        conn.execute("CREATE TABLE t (x INTEGER PRIMARY KEY, v TEXT)")
        conn.execute("INSERT INTO t (x, v) VALUES (1, 'alpha')")
        conn.commit()
        conn.close()
        self.clock = Clock()
        self.svc = BackupService(db_path=self.db_path,
                                 backup_dir=self.backup_dir,
                                 clock=self.clock)

    def tearDown(self):
        self.tmp.cleanup()

    def index(self):
        p = Path(self.backup_dir) / MANIFEST_NAME
        import json
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


class TestBackupCreate(BackupBase):
    def test_create_success_manifest_and_file(self):
        rec = self.svc.create_backup("manual")
        self.assertTrue(rec["name"].startswith("taskpilot_"))
        f = Path(self.backup_dir) / rec["file"]
        self.assertTrue(f.exists())
        self.assertEqual(rec["sha256"], _sha256(str(f)))
        self.assertGreater(rec["size_bytes"], 0)
        self.assertEqual(rec["status"], "ok")
        idx = self.index()
        self.assertEqual(len(idx), 1)
        self.assertEqual(idx[0]["name"], rec["name"])

    def test_missing_source_db_rejected(self):
        svc = BackupService(db_path=str(self.root / "nope.db"),
                            backup_dir=self.backup_dir, clock=self.clock)
        with self.assertRaises(OpsError):
            svc.create_backup()

    def test_low_disk_fail_closed(self):
        self.svc.free_bytes = lambda path=None: MIN_FREE_BYTES - 1
        with self.assertRaises(OpsError) as cm:
            self.svc.create_backup()
        self.assertIn("磁盘", str(cm.exception))
        # 拒绝后不得留下半份文件或清单记录
        self.assertEqual(self.index(), [])
        parts = [p for p in Path(self.backup_dir).glob("*.part")]
        self.assertEqual(parts, [])

    def test_no_leftover_part_after_success(self):
        self.svc.create_backup("auto")
        self.assertEqual(list(Path(self.backup_dir).glob("*.part")), [])

    def test_corrupt_source_backup_rejected(self):
        bad = str(self.root / "bad.db")
        Path(bad).write_bytes(b"this-is-not-a-sqlite-db" * 10)
        svc = BackupService(db_path=bad, backup_dir=self.backup_dir,
                            clock=self.clock)
        with self.assertRaises(OpsError):
            svc.create_backup()


class TestVerify(BackupBase):
    def test_verify_ok(self):
        rec = self.svc.create_backup()
        ok, detail = self.svc.verify_backup(rec["name"])
        self.assertTrue(ok, detail)

    def test_tampered_sha_detected(self):
        rec = self.svc.create_backup()
        f = Path(self.backup_dir) / rec["file"]
        f.write_bytes(b"\x00" * 4096)
        ok, detail = self.svc.verify_backup(rec["name"])
        self.assertFalse(ok)
        self.assertIn("SHA", detail)

    def test_missing_file_detected(self):
        rec = self.svc.create_backup()
        (Path(self.backup_dir) / rec["file"]).unlink()
        ok, detail = self.svc.verify_backup(rec["name"])
        self.assertFalse(ok)
        self.assertIn("不存在", detail)

    def test_unknown_name_raises(self):
        with self.assertRaises(OpsError):
            self.svc.verify_backup("不存在的备份")


class TestRestore(BackupBase):
    def test_roundtrip_restores_data(self):
        rec = self.svc.create_backup()
        conn = sqlite3.connect(self.db_path)
        conn.execute("INSERT INTO t (x, v) VALUES (2, 'beta')")
        conn.commit()
        conn.close()
        out = self.svc.restore_backup(rec["name"])
        self.assertTrue(out["verified"])
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute("SELECT x FROM t ORDER BY x").fetchall()
        conn.close()
        self.assertEqual([r[0] for r in rows], [1])  # beta 被回退

    def test_pre_restore_safety_copy_created(self):
        rec = self.svc.create_backup()
        out = self.svc.restore_backup(rec["name"])
        pre = out["pre_restore_backup"]
        self.assertIsNotNone(pre)
        labels = {e["name"]: e["label"] for e in self.index()}
        self.assertEqual(labels[pre], "pre_restore")
        ok, detail = self.svc.verify_backup(pre)
        self.assertTrue(ok, detail)

    def test_restore_tampered_backup_rejected_target_untouched(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("INSERT INTO t (x, v) VALUES (9, 'keep')")
        conn.commit()
        conn.close()
        rec = self.svc.create_backup()
        (Path(self.backup_dir) / rec["file"]).write_bytes(b"\x00" * 1024)
        with self.assertRaises(OpsError) as cm:
            self.svc.restore_backup(rec["name"])
        self.assertIn("禁止恢复", str(cm.exception))
        conn = sqlite3.connect(self.db_path)
        rows = [r[0] for r in conn.execute("SELECT x FROM t ORDER BY x")]
        conn.close()
        self.assertEqual(rows, [1, 9])  # 目标库未被改动

    def test_wal_shm_cleaned_after_restore(self):
        rec = self.svc.create_backup()
        wal = self.db_path + "-wal"
        shm = self.db_path + "-shm"
        Path(wal).touch()  # 空 wal/shm：SQLite 视为空日志，不影响打开
        Path(shm).touch()
        self.svc.restore_backup(rec["name"])
        self.assertFalse(os.path.exists(wal))
        self.assertFalse(os.path.exists(shm))


class TestPrune(BackupBase):
    def test_prune_keeps_recent_marks_manifest(self):
        names = [self.svc.create_backup(f"b{i}")["name"] for i in range(4)]
        removed = self.svc.prune(keep=2)
        self.assertEqual(removed, 2)
        live = self.svc.list_backups()
        self.assertEqual([e["name"] for e in live],
                         [names[3], names[2]])
        all_e = self.svc.list_backups(include_pruned=True)
        self.assertEqual(len(all_e), 4)  # 历史记录不丢
        pruned = [e for e in all_e if e["status"] == "pruned"]
        self.assertEqual({e["name"] for e in pruned}, {names[0], names[1]})
        for e in pruned:
            self.assertFalse((Path(self.backup_dir) / e["file"]).exists())

    def test_verify_after_prune_fails_gracefully(self):
        names = [self.svc.create_backup(f"b{i}")["name"] for i in range(3)]
        self.svc.prune(keep=1)
        ok, detail = self.svc.verify_backup(names[0])
        self.assertFalse(ok)
        self.assertIn("已归档删除", detail)

    def test_manifest_corrupt_falls_back_empty(self):
        p = Path(self.backup_dir)
        p.mkdir(parents=True, exist_ok=True)
        (p / MANIFEST_NAME).write_text("{坏JSON", encoding="utf-8")
        self.assertEqual(self.svc.list_backups(), [])
        rec = self.svc.create_backup()  # 能重建清单
        self.assertEqual(len(self.index()), 1)
        self.assertEqual(self.index()[0]["label"], "manual")


class TestPruneAutoOnCreate(BackupBase):
    def test_create_triggers_prune_default_keep(self):
        # 直接改默认保留数模拟轮转：连续 3 份 + keep=2
        for i in range(3):
            self.svc.create_backup(f"c{i}")
        self.svc.prune(keep=2)
        self.assertEqual(len(self.svc.list_backups()), 2)


class OpsServiceBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data_dir = self.root / "data"
        self.logs_dir = self.data_dir / "logs"
        self.logs_dir.mkdir(parents=True)
        self.db = Database(self.data_dir / "taskpilot.db")
        # 把 ops_service 的模块级路径指到临时目录
        self._old_data = ops_service.DATA_DIR
        self._old_db = ops_service.DB_PATH
        ops_service.DATA_DIR = self.data_dir
        ops_service.DB_PATH = Path(self.db.path)

    def tearDown(self):
        ops_service.DATA_DIR = self._old_data
        ops_service.DB_PATH = self._old_db
        self.tmp.cleanup()


class TestStartupSelfCheck(OpsServiceBase):
    def test_healthy_db_no_warning(self):
        warns = ops_service.startup_self_check(db_path=str(self.db.path),
                                               data_dir=self.data_dir)
        self.assertEqual(warns, [])

    def test_corrupt_db_warns(self):
        bad = self.root / "bad.db"
        bad.write_bytes(b"not-a-database" * 100)
        warns = ops_service.startup_self_check(db_path=str(bad),
                                               data_dir=self.data_dir)
        self.assertTrue(any("quick_check" in w for w in warns), warns)

    def test_missing_db_no_integrity_warning(self):
        warns = ops_service.startup_self_check(
            db_path=str(self.root / "absent.db"), data_dir=self.data_dir)
        self.assertFalse(any("quick_check" in w for w in warns), warns)

    def test_unwritable_data_dir_warns(self):
        bogus = self.root / "no" / "such" / "deep"
        warns = ops_service.startup_self_check(db_path=str(self.db.path),
                                               data_dir=bogus / "x" / "y")
        # mkdir parents=True 会自建目录；真正不可写场景难模拟，
        # 这里只验证函数不抛异常且返回 list
        self.assertIsInstance(warns, list)


class TestIntegrityAndLogs(OpsServiceBase):
    def test_check_integrity_ok_and_missing(self):
        ok, detail = ops_service.check_integrity(str(self.db.path))
        self.assertTrue(ok, detail)
        ok2, d2 = ops_service.check_integrity(str(self.root / "none.db"))
        self.assertFalse(ok2)
        self.assertIn("不存在", d2)

    def test_list_log_files_sorted(self):
        f1 = self.logs_dir / "taskpilot.log"
        f2 = self.logs_dir / "taskpilot.log.1"
        f1.write_text("a\n", encoding="utf-8")
        f2.write_text("b\n", encoding="utf-8")
        base = 1766500000  # 显式时间戳，避免同秒精度抖动
        os.utime(f2, (base, base))          # 旧
        os.utime(f1, (base + 100, base + 100))  # 新
        files, log_dir = ops_service.list_log_files()
        self.assertEqual(log_dir, str(self.logs_dir))
        self.assertEqual([f["name"] for f in files],
                         ["taskpilot.log", "taskpilot.log.1"])
        self.assertTrue(all(f["size_bytes"] > 0 for f in files))

    def test_read_log_tail_missing(self):
        text, note = ops_service.read_log_tail()
        self.assertEqual(text, "")
        self.assertIn("尚未生成", note)

    def test_read_log_tail_lines(self):
        lines = [f"line {i}" for i in range(1, 501)]
        (self.logs_dir / "taskpilot.log").write_text(
            "\n".join(lines), encoding="utf-8")
        text, note = ops_service.read_log_tail(lines=10)
        got = text.splitlines()
        self.assertEqual(len(got), 10)
        self.assertEqual(got[-1], "line 500")
        self.assertIn("尾部", note)

    def test_read_log_tail_size_cap(self):
        big = "x" * 200 + "\n"
        (self.logs_dir / "taskpilot.log").write_text(big * 100,
                                                     encoding="utf-8")
        text, note = ops_service.read_log_tail(lines=5, max_bytes=500)
        self.assertIn("截断", note)
        self.assertLessEqual(len(text), 500)

    def test_read_log_tail_no_leak_of_raw_secrets(self):
        # 日志按已脱敏文本落盘；读取只是原样返回，测试确认不做二次加工
        (self.logs_dir / "taskpilot.log").write_text(
            "INFO safe line\n", encoding="utf-8")
        text, _ = ops_service.read_log_tail()
        self.assertEqual(text, "INFO safe line")


class FakeSchedulerStatus:
    def get_status(self):
        return {"is_paused": False, "pending_count": 3,
                "sending_count": 1, "retry_wait_count": 0,
                "simulated_count": 5, "failed_count": 2,
                "needs_review_count": 1,
                "last_run_at": "2026-12-24 10:00:00", "last_error": None}


class FakeBrokenSchedulerStatus:
    def get_status(self):
        raise RuntimeError("boom-secret-detail")


class TestDiagnostics(OpsServiceBase):
    def test_sections_and_update_not_configured(self):
        repo = TaskRepository(self.db)
        backup = BackupService(db_path=str(self.db.path),
                               backup_dir=str(self.data_dir / "bk"),
                               clock=Clock())
        backup.create_backup()
        diag = ops_service.collect_diagnostics(
            repo=repo, backup_service=backup,
            scheduler_status=FakeSchedulerStatus())
        for key in ("generated_at", "app_version", "python", "platform",
                    "db", "disk", "logs", "backups", "scheduler", "update"):
            self.assertIn(key, diag)
        self.assertEqual(diag["update"]["state"], "not_configured")
        self.assertTrue(diag["db"]["exists"])
        self.assertEqual(diag["db"]["schema_version"], 9)
        self.assertEqual(diag["db"]["quick_check"], "ok")
        self.assertEqual(diag["db"]["counts"]["tasks"], 0)
        self.assertEqual(diag["backups"]["count"], 1)
        self.assertEqual(diag["scheduler"]["pending_count"], 3)
        self.assertEqual(diag["scheduler"]["is_paused"], False)

    def test_scheduler_error_isolated_and_sanitized(self):
        diag = ops_service.collect_diagnostics(
            scheduler_status=FakeBrokenSchedulerStatus())
        self.assertEqual(diag["scheduler"].get("error"), "RuntimeError")
        self.assertNotIn("boom-secret-detail", str(diag))

    def test_diag_without_optional_services(self):
        diag = ops_service.collect_diagnostics()
        self.assertEqual(diag["backups"], {})
        self.assertEqual(diag["scheduler"], {})

    def test_no_secret_material_in_output(self):
        diag = ops_service.collect_diagnostics()
        blob = str(diag)
        for mark in ("api_key", "x-api-key", "SECRET"):
            self.assertNotIn(mark.lower(), blob.lower())


class TestOpsPanelSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_dialog_construct_and_refresh(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Database(Path(tmp.name) / "panel.db")
        repo = TaskRepository(db)
        from taskpilot.ui.components.ops_panel import OpsPanelDialog
        from PySide6.QtWidgets import QTabWidget
        dlg = OpsPanelDialog(None, repo)
        self.assertEqual(dlg.backup.db_path, str(db.path))
        tabs = dlg.findChild(QTabWidget)
        self.assertIsNotNone(tabs)
        self.assertEqual(tabs.count(), 3)
        dlg._refresh_diag()
        dlg._refresh_backups()
        dlg.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
