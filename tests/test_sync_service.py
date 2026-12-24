"""SyncService 功能测试（TP-API-001-R4）。

验证核心逻辑: import_tasks 去重/wxid过滤/节点保护/sync_now 互斥锁。
沿用 MockRepo/MockAdapter 模式，避免 Database 上下文管理。"""

import json
import sqlite3
import threading
import unittest
from unittest.mock import MagicMock


# ---- MockRepo: supports get_setting/set_setting/create/upsert_external_meta/add_sync_status_log/find_external/db ----

class MockRepo:
    def __init__(self):
        self._settings = {}
        self._tasks = {}          # tid(int) → full-task-like dict
        self._ext_map = {}        # dedup_key(str) → meta-like dict
        self._next_tid = 1
        self._next_int_id = 1     # numeric id returned by create()
        self.create_errors = False
        self.db = MagicMock()

    def get_setting(self, key):
        return self._settings.get(key)

    def set_setting(self, key, value):
        self._settings[key] = value

    def create(self, task=None, **kw):
        """Return a new unique int ID and save a minimal task dict."""
        if self.create_errors:
            raise sqlite3.IntegrityError("DB write failure")
        tid = self._next_int_id; self._next_int_id += 1
        # Handle both dict-like payloads and object-like Task instances
        payload = {}
        if hasattr(task, "export_dict"):
            try:
                d = task.export_dict()
                if isinstance(d, dict): payload.update(d)
            except Exception: pass
        elif isinstance(task, dict):
            payload.update(task)
        else:
            payload.update(kw)
        rec = {"id": tid, "external_task_id": None}
        for k, v in payload.items():
            if isinstance(k, str): rec[k] = v
        self._tasks[tid] = rec
        return tid

    def upsert_external_meta(self, meta):
        tid = meta.get("task_id")
        ext = meta.get("external_task_id")
        if tid is not None:
            self._ext_map[str(tid)] = meta
        if ext is not None:
            self._ext_map[ext] = meta
        # Keep the full-task dict updated for find_external
        if tid and tid in self._tasks:
            self._tasks[tid].update({k: v for k, v in meta.items()
                                     if k in ("external_task_id", "platform",
                                              "title", "wxid", "group_name",
                                              "status", "message")})

    def find_external(self, external_id):
        """Return a dict with at least 'id' (matching internal PK), plus common keys."""
        raw = self._ext_map.get(external_id)
        if not raw:
            return None
        # Build a record matching what the import loop expects
        rec = {"id": raw.get("task_id")}
        for k in ("external_task_id", "platform", "title", "wxid",
                  "group_name", "status", "message"):
            if k in raw:
                rec[k] = raw[k]
        return rec

    def add_sync_status_log(self, *a, **kw):
        pass


class MockAdapter:
    """模拟任务适配器."""
    simulated = True
    supports_incremental = True

    def __init__(self, records=None, error=None):
        self._records = records
        self.error = error
        self.last_max_updated_at = None

    def fetch_tasks(self, updated_since=None):
        if self.error: raise self.error
        r = self._records if not callable(self._records) else self._records()
        return [] if r is None else r


def _rec(eid="t1", plat="hnwb", wxid="wxid_n", title="T", group="G", msg="Hello", status="pending"):
    return {
        "external_task_id": eid, "platform": plat, "title": title, "group_name": group,
        "message": msg, "scheduled_at": "2026-06-01T10:00:00", "status": status,
        "wxid": wxid, "created_at": "2026-06-01T09:00:00", "updated_at": "2026-06-01T09:30:00",
    }


# ---- Builder ----

def _build(node_wxid="wxid_n", changing=False):
    from taskpilot.services.sync_service import SyncService
    from taskpilot.migrations import NODE_CHANGE_LOCK_KEY, NODE_CONFIG_KEY

    repo = MockRepo()
    repo.set_setting(NODE_CONFIG_KEY, json.dumps({"wxid": node_wxid}))
    if changing:
        repo.set_setting(NODE_CHANGE_LOCK_KEY, "1")
    else:
        try: repo._settings.pop(NODE_CHANGE_LOCK_KEY, None)
        except Exception: pass

    api_mock = MagicMock()
    api_mock.get_config.return_value = {"mode": "mock"}
    api_mock.record_sync_result = lambda r, **_: None

    class NodeMock:
        _node_wxid = node_wxid
        def get_node(self): return {"state": "configured", "wxid": self._node_wxid}
        def get_state(self): return "configured"
        def get_is_changing(self): return changing
        def validate_task_wxid(self, wxid):
            if wxid is None or not str(wxid).strip():
                return (False, "empty wxid")
            if wxid == node_wxid:
                return (True, "")
            return (False, f"wxid mismatch: {wxid}")

    return SyncService(repo, adapter=MockAdapter(), node_service=NodeMock(), api_config=api_mock), repo


# ============================================================
# Tests
# ============================================================

class TestImportBasic(unittest.TestCase):
    def test_single_insert(self):
        s, _ = _build()
        r = s.import_tasks([_rec()])
        self.assertEqual(r["inserted"], 1); self.assertEqual(r["skipped"], 0)

    def test_empty(self):
        s, _ = _build()
        r = s.import_tasks([])
        self.assertEqual(r["inserted"], 0)

    def test_detailed_keys(self):
        s, _ = _build()
        r = s.import_tasks([_rec()], detailed=True)
        expected = {"inserted","skipped","skipped_wxid_mismatch","skipped_wxid_empty",
                     "fetched","failed","skipped_duplicate","skipped_format",
                     "skipped_node_change","errors","simulated","updated",
                     "skipped_detail_error","skipped_unsupported_type","inserted_paused"}
        missing = expected - set(r.keys())
        self.assertEqual(missing, set(), f"Missing: {missing}")


class TestPlatformIsolation(unittest.TestCase):
    """Same external_id, different platform → each inserts."""

    def test_hnwb_then_sxjob(self):
        s, _ = _build()
        self.assertEqual(s.import_tasks([_rec(eid="same", plat="hnwb")])["inserted"], 1)
        self.assertEqual(s.import_tasks([_rec(eid="same", plat="sxjob")])["inserted"], 1)


class TestWxidFiltering(unittest.TestCase):
    def test_none_blocked(self):
        s, _ = _build(); r = s.import_tasks([_rec(wxid=None)], detailed=True)
        self.assertEqual(r["inserted"], 0); self.assertEqual(r["skipped"], 1)

    def test_empty_str_blocked(self):
        s, _ = _build(); r = s.import_tasks([_rec(wxid="")], detailed=True)
        self.assertEqual(r["inserted"], 0); self.assertEqual(r["skipped"], 1)

    def test_whitespace_blocked(self):
        s, _ = _build(); r = s.import_tasks([_rec(wxid="   ")], detailed=True)
        self.assertEqual(r["inserted"], 0); self.assertEqual(r["skipped"], 1)

    def test_mismatch_blocked(self):
        s, _ = _build(node_wxid="wxid_real"); r = s.import_tasks([_rec(wxid="wxid_other")], detailed=True)
        self.assertEqual(r["inserted"], 0); self.assertEqual(r["skipped"], 1)

    def test_matching_allowed(self):
        s, _ = _build(node_wxid="wxid_match"); r = s.import_tasks([_rec(wxid="wxid_match")])
        self.assertEqual(r["inserted"], 1)


class TestNodeChangeProtection(unittest.TestCase):
    def setUp(self):
        self.s, _ = _build(changing=True)

    def test_blocked(self):
        r = self.s.import_tasks([_rec()])
        self.assertEqual(r["inserted"], 0)


class TestDuplicate(unittest.TestCase):
    def test_in_batch(self):
        s, _ = _build()
        r = s.import_tasks([_rec(eid="d"), _rec(eid="d")], detailed=True)
        self.assertEqual(r["inserted"], 1); self.assertEqual(r["skipped_duplicate"], 1)

    def test_across_batches(self):
        s, _ = _build()
        s.import_tasks([_rec(eid="c")])
        r2 = s.import_tasks([_rec(eid="c", title="v2")], detailed=True)
        self.assertEqual(r2["inserted"], 0); self.assertEqual(r2["skipped_duplicate"], 1)


class TestSyncNow(unittest.TestCase):
    def test_no_adapter_raises(self):
        s, _ = _build()
        with self.assertRaises(NotImplementedError):
            # Temporarily remove adapter
            old = s.adapter; s.adapter = None
            try: s.sync_now()
            finally: s.adapter = old

    def test_mutex_busy(self):
        s, _ = _build()
        s._sync_lock.acquire()
        r = s.sync_now()
        self.assertTrue(r.get("busy"))
        s._sync_lock.release()

    def test_releases_lock(self):
        s, _ = _build()
        s.sync_now(); r = s.sync_now()
        self.assertFalse(r.get("busy"))


class TestFetchErrors(unittest.TestCase):
    def test_runtime_error(self):
        from taskpilot.services.sync_service import SyncService
        repo = MockRepo(); a = MockAdapter(error=RuntimeError("conn refused"))
        svc = SyncService(repo, adapter=a)
        r = svc.sync_now()
        self.assertEqual(r["failed"], 1)

    def test_non_list(self):
        from taskpilot.services.sync_service import SyncService
        repo = MockRepo(); a = MockAdapter(records=lambda: "not-list")
        svc = SyncService(repo, adapter=a)
        r = svc.sync_now()
        self.assertEqual(r["failed"], 1)


class TestFormatErrors(unittest.TestCase):
    def test_missing_required(self):
        s, _ = _build()
        incomplete = {"external_task_id": "bad", "platform": "hnwb"}
        r = s.import_tasks([incomplete], detailed=True)
        self.assertEqual(r["inserted"], 0)

    def test_mixed(self):
        s, _ = _build()
        recs = [_rec(eid="ok"), {"external_task_id":"bad","platform":"hnwb"}, _rec(eid="ok2")]
        r = s.import_tasks(recs, detailed=True)
        self.assertEqual(r["inserted"], 2); self.assertEqual(r["skipped_format"], 1)


class TestDbFailure(unittest.TestCase):
    def test_db_write_skip(self):
        s, _ = _build(); _.create_errors = True
        r = s.import_tasks([_rec()], detailed=True)
        self.assertEqual(r["inserted"], 0); self.assertEqual(r["skipped"], 1)


class TestIncrementalCursor(unittest.TestCase):
    def test_advances_on_success(self):
        from taskpilot.services.sync_service import SyncService
        saved = [None]; repo = MockRepo()
        repo.set_setting("node_config", json.dumps({"wxid": "wxid_n"}))
        api_cfg = MagicMock(); api_cfg.get_config.return_value = {"incremental_cursor":"2026-05"}
        api_cfg.set_incremental_cursor = lambda v: saved.__setitem__(0, v)
        api_cfg.record_sync_result = lambda r, **_: None
        a = MockAdapter(records=[_rec()]); a.last_max_updated_at = "2026-06-01T12:00:00"
        class _NodeMock:
            def get_node(self): return {"state": "configured", "wxid": "wxid_n"}
            def validate_task_wxid(self, wxid):
                if not wxid or not str(wxid).strip(): return (False, "empty")
                return (True, "") if wxid == "wxid_n" else (False, "mismatch")
        svc = SyncService(repo, adapter=a, api_config=api_cfg, node_service=_NodeMock())
        svc.sync_now()
        self.assertEqual(saved[0], "2026-06-01T12:00:00")

    def test_not_pushed_when_changing(self):
        from taskpilot.services.sync_service import SyncService
        from taskpilot.migrations import NODE_CHANGE_LOCK_KEY
        saved = [None]; repo = MockRepo()
        repo.set_setting(NODE_CHANGE_LOCK_KEY, "1")
        repo.set_setting("node_config", json.dumps({"wxid": "wxid_n"}))
        api_cfg = MagicMock(); api_cfg.get_config.return_value = {"incremental_cursor":"2026-05"}
        api_cfg.set_incremental_cursor = lambda v: saved.__setitem__(0, v)
        api_cfg.record_sync_result = lambda r, **_: None
        a = MockAdapter(records=[_rec()]); a.last_max_updated_at = "2026-06-01T12:00:00"
        class _NodeMock:
            def get_node(self): return {"state": "configured", "wxid": "wxid_n"}
            def validate_task_wxid(self, wxid): return (True, "")
        svc = SyncService(repo, adapter=a, api_config=api_cfg, node_service=_NodeMock())
        svc.sync_now()
        self.assertIsNone(saved[0])


if __name__ == "__main__":
    unittest.main()
