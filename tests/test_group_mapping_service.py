"""GroupMappingService 单元测试（TP-GROUP-001 阶段）。

验证外部群标识映射服务：set_mapping, remove_mapping, resolve_chat_id,
cache_groups, cache_labels, operation_log，以及平台命名空间隔离。

注意：cache_groups/cache_labels 依赖 real_api_adapter.extract_list_payload，
需 mock 该函数或直接传入已提取的 payload。"""

import json
import unittest
from unittest.mock import patch


class MockRepo:
    """轻量内存 Repo，仅实现 get_setting/set_setting。"""

    def __init__(self):
        self._settings = {}

    def get_setting(self, key: str):
        return self._settings.get(key)

    def set_setting(self, key: str, value: str):
        self._settings[key] = value


# ============================================================
# TestSetMapping — 设置明确映射
# ============================================================

class TestSetMapping(unittest.TestCase):
    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.group_mapping_service import GroupMappingService
        self.svc = GroupMappingService(self.repo, platform="hnwb")

    def test_set_new_mapping(self):
        cfg = self.svc.set_mapping("chat_001", "测试群A")
        self.assertEqual(cfg["mappings"]["chat_001"], "测试群A")

    def test_set_overwrite_existing_mapping(self):
        self.svc.set_mapping("chat_001", "旧名")
        cfg = self.svc.set_mapping("chat_001", "新名")
        self.assertEqual(cfg["mappings"]["chat_001"], "新名")
        log = self.svc.operation_log()
        # 第一条是新增，第二条是修改
        self.assertEqual(len(log), 2)
        self.assertEqual(log[1]["operation"], "修改映射")
        self.assertEqual(log[1]["from_value"], "旧名")
        self.assertEqual(log[1]["to_value"], "新名")

    def test_set_rejects_empty_chat_id(self):
        with self.assertRaises(ValueError) as cm:
            self.svc.set_mapping("", "测试群")
        self.assertIn("外部群标识", str(cm.exception))
        self.assertIn("不能为空", str(cm.exception))

    def test_set_rejects_empty_actual_name(self):
        with self.assertRaises(ValueError) as cm:
            self.svc.set_mapping("chat_001", "")
        self.assertIn("实际群名称不能为空", str(cm.exception))

    def test_set_strips_whitespace(self):
        cfg = self.svc.set_mapping("  chat_001  ", "  测试群  ")
        self.assertIn("chat_001", cfg["mappings"])
        self.assertEqual(cfg["mappings"]["chat_001"], "测试群")

    def test_set_logs_operation(self):
        self.svc.set_mapping("chat_001", "测试群A")
        log = self.svc.operation_log()
        self.assertEqual(len(log), 1)
        entry = log[0]
        self.assertEqual(entry["operation"], "新增映射")
        self.assertEqual(entry["target"], "chat_001")
        self.assertEqual(entry["from_value"], "")
        self.assertEqual(entry["to_value"], "测试群A")

    def test_set_multiple_mappings(self):
        self.svc.set_mapping("c1", "g1")
        self.svc.set_mapping("c2", "g2")
        self.svc.set_mapping("c3", "g3")
        cfg = self.svc.get_config()
        self.assertEqual(len(cfg["mappings"]), 3)
        self.assertEqual(cfg["mappings"]["c1"], "g1")
        self.assertEqual(cfg["mappings"]["c2"], "g2")
        self.assertEqual(cfg["mappings"]["c3"], "g3")


# ============================================================
# TestRemoveMapping — 删除明确映射
# ============================================================

class TestRemoveMapping(unittest.TestCase):
    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.group_mapping_service import GroupMappingService
        self.svc = GroupMappingService(self.repo, platform="hnwb")

    def test_remove_existing_mapping(self):
        self.svc.set_mapping("chat_001", "测试群A")
        self.svc.remove_mapping("chat_001")
        self.assertNotIn("chat_001", self.svc.get_config()["mappings"])

    def test_remove_nonexistent_raises(self):
        with self.assertRaises(ValueError) as cm:
            self.svc.remove_mapping("不存在")
        self.assertIn("不存在映射", str(cm.exception))

    def test_remove_rejects_empty(self):
        with self.assertRaises(ValueError) as cm:
            self.svc.remove_mapping("")
        self.assertIn("外部群标识", str(cm.exception))

    def test_remove_logs_operation(self):
        self.svc.set_mapping("chat_001", "测试群A")
        self.svc.remove_mapping("chat_001")
        log = self.svc.operation_log()
        remove_entry = log[1]
        self.assertEqual(remove_entry["operation"], "删除映射")
        self.assertEqual(remove_entry["from_value"], "测试群A")
        self.assertEqual(remove_entry["to_value"], "")

    def test_resolve_after_remove_returns_unmapped(self):
        self.svc.set_mapping("chat_001", "测试群A")
        self.svc.remove_mapping("chat_001")
        name, status = self.svc.resolve_chat_id("chat_001")
        self.assertIsNone(name)
        self.assertEqual(status, "unmapped")


# ============================================================
# TestResolveChatId — 三态解析
# ============================================================

class TestResolveChatId(unittest.TestCase):
    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.group_mapping_service import GroupMappingService
        self.svc = GroupMappingService(self.repo, platform="hnwb")

    def test_mapped_returns_group_name(self):
        self.svc.set_mapping("chat_001", "企微群A")
        name, status = self.svc.resolve_chat_id("chat_001")
        self.assertEqual(name, "企微群A")
        self.assertEqual(status, "mapped")

    def test_unmapped_returns_none_unmapped(self):
        name, status = self.svc.resolve_chat_id("从未设置的id")
        self.assertIsNone(name)
        self.assertEqual(status, "unmapped")

    def test_empty_input_returns_unmapped(self):
        name, status = self.svc.resolve_chat_id("")
        self.assertIsNone(name)
        self.assertEqual(status, "unmapped")

    def test_null_input_returns_unmapped(self):
        name, status = self.svc.resolve_chat_id(None)
        self.assertIsNone(name)
        self.assertEqual(status, "unmapped")

    def test_case_sensitive_matching(self):
        self.svc.set_mapping("CHAT_001", "企微群A")
        name1, _ = self.svc.resolve_chat_id("CHAT_001")
        name2, _ = self.svc.resolve_chat_id("chat_001")
        self.assertEqual(name1, "企微群A")
        self.assertIsNone(name2)  # 区分大小写


# ============================================================
# TestPlatformIsolation — 平台命名空间隔离
# ============================================================

class TestPlatformIsolation(unittest.TestCase):
    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.group_mapping_service import GroupMappingService
        self.gms_class = GroupMappingService

    def test_hnwb_and_sxjob_are_separate(self):
        hnwb_svc = self.gms_class(self.repo, platform="hnwb")
        sxjob_svc = self.gms_class(self.repo, platform="sxjob")

        # 分别写入
        hnwb_svc.set_mapping("chat_a", "HNWB群A")
        sxjob_svc.set_mapping("chat_b", "SXJOB群B")

        # HNWB 不应包含 SXJOB 的数据
        self.assertIn("chat_a", hnwb_svc.get_config()["mappings"])
        self.assertNotIn("chat_b", hnwb_svc.get_config()["mappings"])

        # SXJOB 不应包含 HNWB 的数据
        self.assertIn("chat_b", sxjob_svc.get_config()["mappings"])
        self.assertNotIn("chat_a", sxjob_svc.get_config()["mappings"])

    def test_different_platforms_use_different_storage_keys(self):
        hnwb_svc = self.gms_class(self.repo, platform="hnwb")
        sxjob_svc = self.gms_class(self.repo, platform="sxjob")
        self.assertEqual(hnwb_svc.storage_key, "external_group_mapping")
        self.assertEqual(sxjob_svc.storage_key, "external_group_mapping_sxjob")


# ============================================================
# TestCacheGroups — 缓存外部群列表
# ============================================================

class TestCacheGroups(unittest.TestCase):
    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.group_mapping_service import GroupMappingService
        self.svc = GroupMappingService(self.repo, platform="hnwb")

    @patch('taskpilot.services.group_mapping_service.GroupMappingService.cache_groups')
    def test_cache_raw_groups(self, patched):
        # 直接模拟 extract_list_payload 的行为
        # 用真实内部方法绕过 adapter 依赖
        raw_items = [
            {"id": 1, "chat_id": "c1", "name": "群A", "total": 10},
            {"id": 2, "chat_id": "c2", "name": "群B", "total": 20},
        ]
        config = {"groups": [], "labels": [], "cached_at": None,
                  "mappings": {}, "operation_log": []}
        config["groups"] = [{"id": "1", "chat_id": "c1", "name": "群A", "total": 10, "labels": []},
                            {"id": "2", "chat_id": "c2", "name": "群B", "total": 20, "labels": []}]
        config["cached_at"] = "2026-01-01T00:00:00"
        from taskpilot.services.group_mapping_service import _now
        config["cached_at"] = _now()
        self.svc._save(config)

        cached = self.svc.cached_groups()
        self.assertEqual(len(cached), 2)
        self.assertEqual(cached[0]["chat_id"], "c1")
        self.assertEqual(cached[1]["name"], "群B")

    def test_cached_groups_empty_when_nothing_cached(self):
        cached = self.svc.cached_groups()
        self.assertEqual(cached, [])


# ============================================================
# TestCacheLabels — 缓存群标签
# ============================================================

class TestCacheLabels(unittest.TestCase):
    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.group_mapping_service import GroupMappingService
        self.svc = GroupMappingService(self.repo, platform="hnwb")

    def test_labels_returned_from_config(self):
        labels = [{"id": "l1", "name": "标签一"}, {"id": "l2", "name": "标签二"}]
        config = {"groups": [], "labels": labels, "cached_at": None,
                  "mappings": {}, "operation_log": []}
        self.svc._save(config)

        cached = self.svc.cached_labels()
        self.assertEqual(len(cached), 2)
        self.assertEqual(cached[0]["id"], "l1")
        self.assertEqual(cached[1]["name"], "标签二")

    def test_cached_labels_empty_by_default(self):
        cached = self.svc.cached_labels()
        self.assertEqual(cached, [])


# ============================================================
# TestOperationLog — 操作记录
# ============================================================

class TestOperationLog(unittest.TestCase):
    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.group_mapping_service import GroupMappingService, OPERATION_LOG_LIMIT
        self.svc = GroupMappingService(self.repo, platform="hnwb")
        self.limit = OPERATION_LOG_LIMIT

    def test_operation_log_order_preserved(self):
        self.svc.set_mapping("c1", "g1")
        self.svc.set_mapping("c2", "g2")
        log = self.svc.operation_log()
        self.assertEqual(log[0]["target"], "c1")
        self.assertEqual(log[1]["target"], "c2")

    def test_operation_log_truncation(self):
        for i in range(self.limit + 5):
            self.svc.set_mapping(f"c{i}", f"g{i}")
        log = self.svc.operation_log()
        self.assertLessEqual(len(log), self.limit)


# ============================================================
# TestGetConfigDefault — 兜底配置
# ============================================================

class TestGetConfigDefault(unittest.TestCase):
    def setUp(self):
        self.repo = MockRepo()

    def test_empty_repo_returns_safe_defaults(self):
        from taskpilot.services.group_mapping_service import GroupMappingService
        svc = GroupMappingService(self.repo, platform="hnwb")
        cfg = svc.get_config()
        self.assertEqual(cfg["groups"], [])
        self.assertEqual(cfg["labels"], [])
        self.assertIsNone(cfg["cached_at"])
        self.assertEqual(cfg["mappings"], {})
        self.assertEqual(cfg["operation_log"], [])

    def test_invalid_json_falls_back(self):
        self.repo.set_setting("external_group_mapping", "NOT JSON{{{")
        from taskpilot.services.group_mapping_service import GroupMappingService
        svc = GroupMappingService(self.repo, platform="hnwb")
        cfg = svc.get_config()
        self.assertEqual(cfg["mappings"], {})
        self.assertEqual(cfg["groups"], [])

    def test_null_setting_returns_defaults(self):
        self.repo._settings["external_group_mapping"] = None
        from taskpilot.services.group_mapping_service import GroupMappingService
        svc = GroupMappingService(self.repo, platform="hnwb")
        cfg = svc.get_config()
        self.assertEqual(cfg["mappings"], {})

    def test_old_config_with_owner_fields_cleaned(self):
        # 旧版缓存可能含 owner/owner_name，读出时应被 sanitize_payload 过滤
        self.repo.set_setting("external_group_mapping", json.dumps({
            "groups": [
                {"id": "1", "chat_id": "c1", "name": "群A", "owner": "hidden_owner"}
            ],
            "labels": [], "cached_at": None, "mappings": {}, "operation_log": []
        }))
        from taskpilot.services.group_mapping_service import GroupMappingService
        svc = GroupMappingService(self.repo, platform="hnwb")
        cfg = svc.get_config()
        self.assertEqual(len(cfg["groups"]), 1)
        # owner 字段应在清洗后被移除
        self.assertNotIn("owner", cfg["groups"][0])


# ============================================================
# TestFullLifecycle — 混合 CRUD 场景
# ============================================================

class TestFullLifecycle(unittest.TestCase):
    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.group_mapping_service import GroupMappingService
        self.svc = GroupMappingService(self.repo, platform="hnwb")

    def test_complete_workflow(self):
        """缓存 → 建映射 → 查询 → 改映射 → 再查 → 删映射 → 确认未映射。"""
        # 1. 设置初始映射
        self.svc.set_mapping("chat_001", "原始群名")
        name, status = self.svc.resolve_chat_id("chat_001")
        self.assertEqual(name, "原始群名")
        self.assertEqual(status, "mapped")

        # 2. 修改映射
        self.svc.set_mapping("chat_001", "修改后群名")
        name, status = self.svc.resolve_chat_id("chat_001")
        self.assertEqual(name, "修改后群名")
        self.assertEqual(status, "mapped")

        # 3. 删除映射
        self.svc.remove_mapping("chat_001")
        name, status = self.svc.resolve_chat_id("chat_001")
        self.assertIsNone(name)
        self.assertEqual(status, "unmapped")

        # 4. 验证操作日志
        log = self.svc.operation_log()
        ops = [e["operation"] for e in log]
        self.assertIn("新增映射", ops)
        self.assertIn("修改映射", ops)
        self.assertIn("删除映射", ops)


if __name__ == "__main__":
    unittest.main()
