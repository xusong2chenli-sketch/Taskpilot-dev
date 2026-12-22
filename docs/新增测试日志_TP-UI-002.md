# 新增专项测试日志：TP-UI-002（0.1.7）

- 命令：python -X utf8 -m unittest tests.test_ui_integration_tp002 -v（offscreen）
- 结果：Ran 34 tests in 12.528s — OK（0 失败 / 0 错误 / 0 跳过）
- 本文件为原始输出全文；原件 原始新增测试日志_TP-UI-002.log 随 ZIP 交付。

```
test_clear_config (tests.test_ui_integration_tp002.ApiConfigPersist.test_clear_config) ... ok
test_key_not_in_log_file (tests.test_ui_integration_tp002.ApiConfigPersist.test_key_not_in_log_file) ... ok
test_save_persist_reopen_and_mask (tests.test_ui_integration_tp002.ApiConfigPersist.test_save_persist_reopen_and_mask) ... ok
test_all_cards_match_sqlite_stats (tests.test_ui_integration_tp002.DashboardStatsConsistency.test_all_cards_match_sqlite_stats) ... ok
test_cards_refresh_after_status_change (tests.test_ui_integration_tp002.DashboardStatsConsistency.test_cards_refresh_after_status_change) ... ok
test_empty_state_shows_zero_and_empty_hint (tests.test_ui_integration_tp002.DashboardStatsConsistency.test_empty_state_shows_zero_and_empty_hint) ... ok
test_dashboard_refresh_error_no_crash (tests.test_ui_integration_tp002.ErrorHandling.test_dashboard_refresh_error_no_crash) ... 工作台数据加载失败：db down
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\dashboard_page.py", line 83, in refresh
    self._refresh_impl()
    ~~~~~~~~~~~~~~~~~~^^
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\dashboard_page.py", line 89, in _refresh_impl
    stats = win.repo.dashboard_stats(datetime.now().strftime("%Y-%m-%d"))
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1176, in __call__
    return self._mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1180, in _mock_call
    return self._execute_mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1241, in _execute_mock_call
    raise effect
RuntimeError: db down
ok
test_group_refresh_error_no_crash (tests.test_ui_integration_tp002.ErrorHandling.test_group_refresh_error_no_crash) ... 群配置加载失败：db down
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\group_page.py", line 144, in refresh
    config = self.win.task_group.get_config()
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1176, in __call__
    return self._mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1180, in _mock_call
    return self._execute_mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1241, in _execute_mock_call
    raise effect
RuntimeError: db down
ok
test_history_refresh_error_no_crash (tests.test_ui_integration_tp002.ErrorHandling.test_history_refresh_error_no_crash) ... 发送记录加载失败：db down
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\history_page.py", line 67, in refresh
    self._refresh_impl()
    ~~~~~~~~~~~~~~~~~~^^
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\history_page.py", line 72, in _refresh_impl
    logs = self.win.repo.search_send_logs(keyword=self.search.text().strip(),
                                          success=self.result_filter.currentData())
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1176, in __call__
    return self._mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1180, in _mock_call
    return self._execute_mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1241, in _execute_mock_call
    raise effect
RuntimeError: db down
ok
test_main_refresh_error_no_crash (tests.test_ui_integration_tp002.ErrorHandling.test_main_refresh_error_no_crash) ... 任务列表加载失败：db down
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\main_window.py", line 768, in refresh
    self._refresh_impl()
    ~~~~~~~~~~~~~~~~~~^^
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\main_window.py", line 772, in _refresh_impl
    rows=self.service.search(status=self.status_filter.currentData(),
                             group_keyword=self.group_search.text(),
                             wxid_keyword=self.wxid_search.text(),
                             external_keyword=self.external_search.text())
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1176, in __call__
    return self._mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1180, in _mock_call
    return self._execute_mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1241, in _execute_mock_call
    raise effect
RuntimeError: db down
ok
test_node_refresh_error_no_crash (tests.test_ui_integration_tp002.ErrorHandling.test_node_refresh_error_no_crash) ... 节点信息加载失败：db down
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\node_page.py", line 66, in refresh
    self._refresh_impl()
    ~~~~~~~~~~~~~~~~~~^^
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\node_page.py", line 71, in _refresh_impl
    node = self.win.node_service.get_node()
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1176, in __call__
    return self._mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1180, in _mock_call
    return self._execute_mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1241, in _execute_mock_call
    raise effect
RuntimeError: db down
ok
test_review_refresh_error_no_crash (tests.test_ui_integration_tp002.ErrorHandling.test_review_refresh_error_no_crash) ... 待核验列表加载失败：db down
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\review_page.py", line 77, in refresh
    self._refresh_impl()
    ~~~~~~~~~~~~~~~~~~^^
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\review_page.py", line 88, in _refresh_impl
    rows = self.review.list_pending()
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1176, in __call__
    return self._mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1180, in _mock_call
    return self._execute_mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1241, in _execute_mock_call
    raise effect
RuntimeError: db down
ok
test_sync_refresh_error_no_crash (tests.test_ui_integration_tp002.ErrorHandling.test_sync_refresh_error_no_crash) ... 同步配置加载失败：db down
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\sync_page.py", line 115, in refresh
    config = self.win.api_config.get_config()
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1176, in __call__
    return self._mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1180, in _mock_call
    return self._execute_mock_call(*args, **kwargs)
           ~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\mock.py", line 1241, in _execute_mock_call
    raise effect
RuntimeError: db down
ok
test_add_update_delete_mapping_and_operation_log (tests.test_ui_integration_tp002.GroupCrud.test_add_update_delete_mapping_and_operation_log) ... ok
test_duplicate_add_rejected (tests.test_ui_integration_tp002.GroupCrud.test_duplicate_add_rejected) ... 新增映射失败：外部群名已存在映射：外部群B（请使用修改而非新增）
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\group_page.py", line 197, in add_mapping
    self.win.task_group.add_mapping(self.mapping_external.text(), self.mapping_actual.text())
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\services\task_group_service.py", line 118, in add_mapping
    raise ValueError(f"外部群名已存在映射：{external}（请使用修改而非新增）")
ValueError: 外部群名已存在映射：外部群B（请使用修改而非新增）
ok
test_enable_disable_and_resolve_safety (tests.test_ui_integration_tp002.GroupCrud.test_enable_disable_and_resolve_safety) ... ok
test_operation_log_persist_reopen (tests.test_ui_integration_tp002.GroupCrud.test_operation_log_persist_reopen) ... ok
test_v5_to_v6_history_visible_in_ui (tests.test_ui_integration_tp002.LegacyUpgradeUi.test_v5_to_v6_history_visible_in_ui) ... ok
test_duplicate_sync_skipped_restores_button (tests.test_ui_integration_tp002.MockSyncGuiResponsive.test_duplicate_sync_skipped_restores_button) ... ok
test_manual_sync_gui_alive_and_task_visible (tests.test_ui_integration_tp002.MockSyncGuiResponsive.test_manual_sync_gui_alive_and_task_visible) ... ok
test_sync_network_error_no_crash (tests.test_ui_integration_tp002.MockSyncGuiResponsive.test_sync_network_error_no_crash) ... 同步失败：kind=network reason=模拟网络异常（测试用，非真实请求）
ok
test_change_node_sweeps_mismatch_and_validates (tests.test_ui_integration_tp002.NodeRuleIntact.test_change_node_sweeps_mismatch_and_validates) ... ok
test_unconfigured_node_rejects_all (tests.test_ui_integration_tp002.NodeRuleIntact.test_unconfigured_node_rejects_all) ... ok
test_validate_rejects_empty_null_space_mismatch (tests.test_ui_integration_tp002.NodeRuleIntact.test_validate_rejects_empty_null_space_mismatch) ... ok
test_confirm_not_sent_no_lease_requeues (tests.test_ui_integration_tp002.ReviewRealService.test_confirm_not_sent_no_lease_requeues) ... ok
test_confirm_sent_no_lease_terminal (tests.test_ui_integration_tp002.ReviewRealService.test_confirm_sent_no_lease_terminal) ... ok
test_live_lease_rejects_then_recovers_after_release (tests.test_ui_integration_tp002.ReviewRealService.test_live_lease_rejects_then_recovers_after_release) ... ok
test_reason_required_by_service (tests.test_ui_integration_tp002.ReviewRealService.test_reason_required_by_service) ... ok
test_search_by_task_id_external_group_and_filter (tests.test_ui_integration_tp002.SendLogQuery.test_search_by_task_id_external_group_and_filter) ... ok
test_simulated_label_and_task_detail_entry (tests.test_ui_integration_tp002.SendLogQuery.test_simulated_label_and_task_detail_entry) ... ok
test_detail_dialog_includes_created_at (tests.test_ui_integration_tp002.TaskListSearchFilterDetail.test_detail_dialog_includes_created_at) ... ok
test_paused_stopped_needs_review_display (tests.test_ui_integration_tp002.TaskListSearchFilterDetail.test_paused_stopped_needs_review_display) ... ok
test_search_by_external_id_and_title (tests.test_ui_integration_tp002.TaskListSearchFilterDetail.test_search_by_external_id_and_title) ... ok
test_status_filter (tests.test_ui_integration_tp002.TaskListSearchFilterDetail.test_status_filter) ... ok

----------------------------------------------------------------------
Ran 34 tests in 12.528s

OK
```
