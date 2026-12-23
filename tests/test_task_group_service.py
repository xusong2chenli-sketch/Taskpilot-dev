"""TaskGroupService 单元测试（TP-GROUP-001 阶段）。

验证群配置管理服务：set_group_name, set_enabled, add/update/remove_mapping,
resolve_group, operation_log，以及所有边界条件。

注意：只使用 SQLite/app_settings，不依赖外部 API 或企业微信。"""

import json
import unittest
from taskpilot.repository import TaskRepository


class MockRepo:
    """轻量内存 Repo，仅实现 get_setting/set_setting 供测试使用。"""

    def __init__(self):
        self._settings = {}

    def get_setting(self, key: str):
        return self._settings.get(key)

    def set_setting(self, key: str, value: str):
        self._settings[key] = value


class TestGetConfig(unittest.TestCase):
    """测试 get_config()——读取 + 兜底 + JSON 损坏处理。"""

    def test_empty_repo_returns_default(self):
        repo = MockRepo()
        from taskpilot.services.task_group_service import TaskGroupService
        svc = TaskGroupService(repo)
        cfg = svc.get_config()
        self.assertEqual(cfg["default_group_name"], "")
        self.assertFalse(cfg.get("enabled"))  # 默认值为 False
        self.assertEqual(cfg["mappings"], {})
        self.assertEqual(cfg["operation_log"], [])

    def test_valid_saved_config_restored(self):
        repo = MockRepo()
        saved = {"default_group_name": "测试群", "enabled": True,
                 "mappings": {"a": "b"}, "updated_at": "2026-01-01T00:00:00"}
        repo.set_setting("api_task_group_config", json.dumps(saved))
        from taskpilot.services.task_group_service import TaskGroupService
        svc = TaskGroupService(repo)
        cfg = svc.get_config()
        self.assertEqual(cfg["default_group_name"], "测试群")
        self.assertTrue(cfg["enabled"])
        self.assertEqual(cfg["mappings"], {"a": "b"})
        self.assertIn("updated_at", cfg)

    def test_invalid_json_falls_back_to_default(self):
        repo = MockRepo()
        repo.set_setting("api_task_group_config", "NOT VALID JSON{{{")
        from taskpilot.services.task_group_service import TaskGroupService
        svc = TaskGroupService(repo)
        cfg = svc.get_config()
        self.assertEqual(cfg["default_group_name"], "")
        self.assertEqual(cfg["mappings"], {})

    def test_null_setting_falls_back_to_default(self):
        repo = MockRepo()
        repo._settings["api_task_group_config"] = None
        from taskpilot.services.task_group_service import TaskGroupService
        svc = TaskGroupService(repo)
        cfg = svc.get_config()
        self.assertEqual(cfg["default_group_name"], "")

    def test_missing_mappings_key_safely_filled(self):
        repo = MockRepo()
        repo.set_setting("api_task_group_config", json.dumps({"default_group_name": "x"}))
        from taskpilot.services.task_group_service import TaskGroupService
        svc = TaskGroupService(repo)
        cfg = svc.get_config()
        self.assertEqual(cfg["mappings"], {})

    def test_invalid_mappings_value_treated_as_empty(self):
        repo = MockRepo()
        repo.set_setting("api_task_group_config", json.dumps({"mappings": "not_a_dict"}))
        from taskpilot.services.task_group_service import TaskGroupService
        svc = TaskGroupService(repo)
        cfg = svc.get_config()
        self.assertEqual(cfg["mappings"], {})


class TestSetGroupName(unittest.TestCase):
    """测试 set_group_name()——设置、修改、清除、操作记录。"""

    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.task_group_service import TaskGroupService
        self.svc = TaskGroupService(self.repo)

    def test_set_group_name(self):
        cfg = self.svc.set_group_name("我的任务群")
        self.assertEqual(cfg["default_group_name"], "我的任务群")
        log = self.svc.operation_log()
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["operation"], "修改默认群名")
        self.assertEqual(log[0]["to_value"], "我的任务群")

    def test_clear_group_name(self):
        self.repo.set_setting("api_task_group_config",
                              json.dumps({"default_group_name": "旧群名"}))
        cfg = self.svc.set_group_name("")
        self.assertEqual(cfg["default_group_name"], "")
        log = self.svc.operation_log()
        self.assertEqual(log[-1]["operation"], "修改默认群名")
        self.assertEqual(log[-1]["to_value"], "")

    def test_strip_whitespace(self):
        cfg = self.svc.set_group_name("   ")
        self.assertEqual(cfg["default_group_name"], "")

    def test_none_treated_as_empty_string(self):
        cfg = self.svc.set_group_name(None)
        self.assertEqual(cfg["default_group_name"], "")


class TestSetEnabled(unittest.TestCase):
    """测试 set_enabled()——启用/停用切换。"""

    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.task_group_service import TaskGroupService
        self.svc = TaskGroupService(self.repo)

    def test_enable(self):
        cfg = self.svc.set_enabled(True)
        self.assertTrue(cfg["enabled"])
        self.assertIn("修改配置" if False else "启用配置",
                      [l["operation"] for l in self.svc.operation_log()])

    def test_disable(self):
        self.repo.set_setting("api_task_group_config", json.dumps({"enabled": True}))
        cfg = self.svc.set_enabled(False)
        self.assertFalse(cfg["enabled"])

    def test_toggle_multiple_times(self):
        self.svc.set_enabled(True)
        self.svc.set_enabled(False)
        self.svc.set_enabled(True)
        log = self.svc.operation_log()
        self.assertEqual(len(log), 3)


class TestAddMapping(unittest.TestCase):
    """测试 add_mapping()——新增映射及边界检查。"""

    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.task_group_service import TaskGroupService
        self.svc = TaskGroupService(self.repo)

    def test_add_mapping_success(self):
        cfg = self.svc.add_mapping("外部A", "企微A")
        cfg2 = self.svc.get_config()
        self.assertEqual(cfg2["mappings"]["外部A"], "企微A")

    def test_add_mapping_rejects_empty_external(self):
        with self.assertRaises(ValueError) as cm:
            self.svc.add_mapping("", "企微A")
        self.assertIn("外部平台群名称不能为空", str(cm.exception))

    def test_add_mapping_rejects_empty_actual(self):
        with self.assertRaises(ValueError) as cm:
            self.svc.add_mapping("外部A", "")
        self.assertIn("实际企业微信群名称不能为空", str(cm.exception))

    def test_add_mapping_rejects_duplicate_external(self):
        self.svc.add_mapping("外部A", "企微A")
        with self.assertRaises(ValueError) as cm:
            self.svc.add_mapping("外部A", "企微B")
        self.assertIn("已存在映射", str(cm.exception))

    def test_add_mapping_logs_operation(self):
        self.svc.add_mapping("外部A", "企微A")
        log = self.svc.operation_log()
        entry = log[0]
        self.assertEqual(entry["operation"], "新增映射")
        self.assertEqual(entry["target"], "外部A")
        self.assertEqual(entry["from_value"], "")
        self.assertEqual(entry["to_value"], "企微A")

    def test_add_mapping_whitespace_stripped(self):
        cfg = self.svc.add_mapping("  外部A  ", "  企微A  ")
        cfg2 = self.svc.get_config()
        self.assertEqual(cfg2["mappings"]["外部A"], "企微A")


class TestUpdateMapping(unittest.TestCase):
    """测试 update_mapping()——修改已有映射。"""

    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.task_group_service import TaskGroupService
        self.svc = TaskGroupService(self.repo)

    def test_update_existing_mapping(self):
        self.svc.add_mapping("外部A", "企微旧")
        cfg = self.svc.update_mapping("外部A", "企微新")
        cfg2 = self.svc.get_config()
        self.assertEqual(cfg2["mappings"]["外部A"], "企微新")

    def test_update_nonexistent_raises(self):
        with self.assertRaises(ValueError) as cm:
            self.svc.update_mapping("不存在", "企微X")
        self.assertIn("不存在映射", str(cm.exception))

    def test_update_rejects_empty_fields(self):
        self.svc.add_mapping("外部A", "企微A")
        with self.assertRaises(ValueError):
            self.svc.update_mapping("", "企微X")
        with self.assertRaises(ValueError):
            self.svc.update_mapping("外部A", "")

    def test_update_logs_from_to(self):
        self.svc.add_mapping("外部A", "企微旧")
        self.svc.update_mapping("外部A", "企微新")
        log = self.svc.operation_log()
        update_entry = log[1]
        self.assertEqual(update_entry["operation"], "修改映射")
        self.assertEqual(update_entry["from_value"], "企微旧")
        self.assertEqual(update_entry["to_value"], "企微新")


class TestRemoveMapping(unittest.TestCase):
    """测试 remove_mapping()——删除映射。"""

    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.task_group_service import TaskGroupService
        self.svc = TaskGroupService(self.repo)

    def test_remove_existing_mapping(self):
        self.svc.add_mapping("外部A", "企微A")
        self.svc.remove_mapping("外部A")
        cfg = self.svc.get_config()
        self.assertNotIn("外部A", cfg["mappings"])

    def test_remove_nonexistent_raises(self):
        with self.assertRaises(ValueError) as cm:
            self.svc.remove_mapping("不存在")
        self.assertIn("不存在映射", str(cm.exception))

    def test_remove_rejects_empty(self):
        with self.assertRaises(ValueError) as cm:
            self.svc.remove_mapping("")
        self.assertIn("外部平台群名称不能为空", str(cm.exception))

    def test_resolve_after_remove_returns_unmapped(self):
        self.svc.set_enabled(True)  # 必须先启用才能进入映射查找
        self.svc.add_mapping("外部A", "企微A")
        self.svc.remove_mapping("外部A")
        name, status = self.svc.resolve_group("外部A")
        self.assertIsNone(name)
        self.assertEqual(status, "unmapped")


class TestResolveGroup(unittest.TestCase):
    """测试 resolve_group()——三态返回（disabled/unmapped/mapped）。"""

    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.task_group_service import TaskGroupService
        self.svc = TaskGroupService(self.repo)

    def test_disabled_returns_none_unmapped(self):
        cfg = self.svc.set_enabled(False)
        name, status = self.svc.resolve_group("任意外部群")
        self.assertIsNone(name)
        self.assertEqual(status, "disabled")

    def test_unmapped_returns_none_unmapped(self):
        self.svc.set_enabled(True)
        name, status = self.svc.resolve_group("从未映射的群")
        self.assertIsNone(name)
        self.assertEqual(status, "unmapped")

    def test_mapped_returns_group_name(self):
        self.svc.set_enabled(True)
        self.svc.add_mapping("外部A", "企微A")
        name, status = self.svc.resolve_group("外部A")
        self.assertEqual(name, "企微A")
        self.assertEqual(status, "mapped")

    def test_empty_external_name_returns_unmapped(self):
        self.svc.set_enabled(True)
        name, status = self.svc.resolve_group("")
        self.assertIsNone(name)
        self.assertEqual(status, "unmapped")

    def test_case_sensitive_match(self):
        self.svc.set_enabled(True)
        self.svc.add_mapping("ExternalA", "企微A")
        name1, _ = self.svc.resolve_group("ExternalA")
        name2, _ = self.svc.resolve_group("externala")
        self.assertEqual(name1, "企微A")
        self.assertIsNone(name2)  # 区分大小写


class TestOperationLog(unittest.TestCase):
    """测试 operation_log()——记录上限截断。"""

    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.task_group_service import TaskGroupService
        from taskpilot.services.task_group_service import OPERATION_LOG_LIMIT
        self.svc = TaskGroupService(self.repo)
        self.limit = OPERATION_LOG_LIMIT

    def test_operation_log_limit_truncation(self):
        # 添加 limit+5 条映射，确认超出部分被截断
        for i in range(self.limit + 5):
            self.svc.add_mapping(f"外部{i}", f"企微{i}")
        log = self.svc.operation_log()
        self.assertLessEqual(len(log), self.limit)

    def test_operation_log_order_preserved(self):
        self.svc.add_mapping("A", "a")
        self.svc.add_mapping("B", "b")
        log = self.svc.operation_log()
        self.assertEqual(log[0]["target"], "A")
        self.assertEqual(log[1]["target"], "B")


class TestCRUDCombinations(unittest.TestCase):
    """混合 CRUD 场景测试。"""

    def setUp(self):
        self.repo = MockRepo()
        from taskpilot.services.task_group_service import TaskGroupService
        self.svc = TaskGroupService(self.repo)

    def test_full_lifecycle(self):
        """新建 → 查询 → 修改 → 再次查询 → 删除 → 确认移除。"""
        self.svc.set_enabled(True)  # resolve_group 需要启用才进入映射查找
        self.svc.add_mapping("Ext", "Actual_Old")
        cfg = self.svc.get_config()
        self.assertEqual(cfg["mappings"]["Ext"], "Actual_Old")

        self.svc.update_mapping("Ext", "Actual_New")
        cfg = self.svc.get_config()
        self.assertEqual(cfg["mappings"]["Ext"], "Actual_New")

        name, status = self.svc.resolve_group("Ext")
        self.assertEqual(name, "Actual_New")
        self.assertEqual(status, "mapped")

        self.svc.remove_mapping("Ext")
        cfg = self.svc.get_config()
        self.assertNotIn("Ext", cfg["mappings"])

        name, status = self.svc.resolve_group("Ext")
        self.assertIsNone(name)
        self.assertEqual(status, "unmapped")

    def test_many_mappings_concurrent_with_resolve(self):
        """批量增加后能正确解析每个映射。"""
        self.svc.set_enabled(True)  # resolve_group 需要启用才进入映射查找
        pairs = [(f"ext_{i}", f"actual_{i}") for i in range(20)]
        for ext, actual in pairs:
            self.svc.add_mapping(ext, actual)

        for ext, actual in pairs:
            name, status = self.svc.resolve_group(ext)
            self.assertEqual(name, actual)
            self.assertEqual(status, "mapped")


if __name__ == "__main__":
    unittest.main()
