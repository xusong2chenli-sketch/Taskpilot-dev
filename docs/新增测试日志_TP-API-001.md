# TP-API-001 专项测试原始日志（57 项，真实 HTTP）

命令：`QT_QPA_PLATFORM=offscreen python -X utf8 -m unittest tests.test_mock_platform_api -v`（cwd=仓库根，Python 3.14.6）

原始输出（未删改）：

```
test_clear_config_clears_cursor (tests.test_mock_platform_api.ApiModeAndConnectionTests.test_clear_config_clears_cursor) ... ok
test_default_mode_mock_and_real_rejected (tests.test_mock_platform_api.ApiModeAndConnectionTests.test_default_mode_mock_and_real_rejected) ... ok
test_key_never_in_logs_during_mock_connection (tests.test_mock_platform_api.ApiModeAndConnectionTests.test_key_never_in_logs_during_mock_connection) ... ok
test_legacy_test_connection_still_no_fake_success (tests.test_mock_platform_api.ApiModeAndConnectionTests.test_legacy_test_connection_still_no_fake_success) ... ok
test_real_adapter_placeholder_rejects (tests.test_mock_platform_api.ApiModeAndConnectionTests.test_real_adapter_placeholder_rejects) ... ok
test_test_mock_connection_ok (tests.test_mock_platform_api.ApiModeAndConnectionTests.test_test_mock_connection_ok) ... ok
test_test_mock_connection_unconfigured (tests.test_mock_platform_api.ApiModeAndConnectionTests.test_test_mock_connection_unconfigured) ... ok
test_test_mock_connection_wrong_key (tests.test_mock_platform_api.ApiModeAndConnectionTests.test_test_mock_connection_wrong_key) ... C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 401: 'Unauthorized'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_content_change_sending_protected (tests.test_mock_platform_api.DedupAndChangeTests.test_content_change_sending_protected) ... ok
test_content_change_updated (tests.test_mock_platform_api.DedupAndChangeTests.test_content_change_updated) ... ok
test_dedup_via_duplicate_incremental_fault (tests.test_mock_platform_api.DedupAndChangeTests.test_dedup_via_duplicate_incremental_fault) ... ok
test_external_status_change_sync (tests.test_mock_platform_api.DedupAndChangeTests.test_external_status_change_sync) ... ok
test_multiple_sync_consistency (tests.test_mock_platform_api.DedupAndChangeTests.test_multiple_sync_consistency) ... ok
test_sqlite_persistence_reopen (tests.test_mock_platform_api.DedupAndChangeTests.test_sqlite_persistence_reopen) ... ok
test_wxid_change_not_bypass_node_rule (tests.test_mock_platform_api.DedupAndChangeTests.test_wxid_change_not_bypass_node_rule) ... ok
test_401_auth (tests.test_mock_platform_api.FaultInjectionTests.test_401_auth) ... 同步失败：kind=auth reason=HTTP 401：API Key 错误（模拟故障注入）
ok
test_403_auth (tests.test_mock_platform_api.FaultInjectionTests.test_403_auth) ... 同步失败：kind=auth reason=HTTP 403：权限不足（模拟故障注入）
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 403: 'Forbidden'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_404_server (tests.test_mock_platform_api.FaultInjectionTests.test_404_server) ... 同步失败：kind=server reason=HTTP 404：任务不存在（模拟故障注入）
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 404: 'Not Found'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_429_server (tests.test_mock_platform_api.FaultInjectionTests.test_429_server) ... 同步失败：kind=server reason=HTTP 429：请求频率超限（模拟故障注入）
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 429: 'Too Many Requests'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_500_server (tests.test_mock_platform_api.FaultInjectionTests.test_500_server) ... 同步失败：kind=server reason=HTTP 500：服务内部错误（模拟故障注入）
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 500: 'Internal Server Error'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_503_server (tests.test_mock_platform_api.FaultInjectionTests.test_503_server) ... 同步失败：kind=server reason=HTTP 503：服务暂时不可用（模拟故障注入）
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 503: 'Service Unavailable'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_bad_json_format (tests.test_mock_platform_api.FaultInjectionTests.test_bad_json_format) ... 同步失败：kind=format reason=服务端返回非法 JSON（无法解析）
ok
test_fault_recovery_next_sync_ok (tests.test_mock_platform_api.FaultInjectionTests.test_fault_recovery_next_sync_ok) ... 同步失败：kind=server reason=HTTP 500：服务内部错误（模拟故障注入）
ok
test_incomplete_page_no_crash (tests.test_mock_platform_api.FaultInjectionTests.test_incomplete_page_no_crash) ... ok
test_missing_field_batch_not_lost (tests.test_mock_platform_api.FaultInjectionTests.test_missing_field_batch_not_lost) ... ok
test_network_timeout (tests.test_mock_platform_api.FaultInjectionTests.test_network_timeout) ... ok
test_sync_failure_preserves_existing_tasks (tests.test_mock_platform_api.FaultInjectionTests.test_sync_failure_preserves_existing_tasks) ... 同步失败：kind=server reason=HTTP 500：服务内部错误（模拟故障注入）
ok
test_unreachable_server_network_error (tests.test_mock_platform_api.FaultInjectionTests.test_unreachable_server_network_error) ... 同步失败：kind=network reason=网络错误：[WinError 10061] 由于目标计算机积极拒绝，无法连接。
ok
test_bad_updated_since_400 (tests.test_mock_platform_api.IncrementalSyncTests.test_bad_updated_since_400) ... C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 400: 'Bad Request'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_cursor_persisted_and_incremental_second_sync (tests.test_mock_platform_api.IncrementalSyncTests.test_cursor_persisted_and_incremental_second_sync) ... ok
test_failed_sync_keeps_cursor (tests.test_mock_platform_api.IncrementalSyncTests.test_failed_sync_keeps_cursor) ... 同步失败：kind=server reason=HTTP 500：服务内部错误（模拟故障注入）
ok
test_incremental_picks_up_new_task (tests.test_mock_platform_api.IncrementalSyncTests.test_incremental_picks_up_new_task) ... ok
test_updated_since_strict_greater (tests.test_mock_platform_api.IncrementalSyncTests.test_updated_since_strict_greater) ... ok
test_exact_match_only_no_fuzzy (tests.test_mock_platform_api.NodeRuleAndFieldTests.test_exact_match_only_no_fuzzy) ... ok
test_full_sync_wxid_filtering (tests.test_mock_platform_api.NodeRuleAndFieldTests.test_full_sync_wxid_filtering) ... ok
test_initial_external_status_mapping (tests.test_mock_platform_api.NodeRuleAndFieldTests.test_initial_external_status_mapping) ... ok
test_timezone_converted_to_local_naive (tests.test_mock_platform_api.NodeRuleAndFieldTests.test_timezone_converted_to_local_naive) ... ok
test_page_param_validation (tests.test_mock_platform_api.PaginationTests.test_page_param_validation) ... ok
test_three_pages_and_adapter_aggregation (tests.test_mock_platform_api.PaginationTests.test_three_pages_and_adapter_aggregation) ... ok
test_adapter_health_check_ok_and_wording (tests.test_mock_platform_api.ServerStartupAuthTests.test_adapter_health_check_ok_and_wording) ... ok
test_adapter_health_check_wrong_key (tests.test_mock_platform_api.ServerStartupAuthTests.test_adapter_health_check_wrong_key) ... ok
test_correct_key_lists_26_tasks (tests.test_mock_platform_api.ServerStartupAuthTests.test_correct_key_lists_26_tasks) ... ok
test_missing_key_401 (tests.test_mock_platform_api.ServerStartupAuthTests.test_missing_key_401) ... ok
test_server_starts_and_health (tests.test_mock_platform_api.ServerStartupAuthTests.test_server_starts_and_health) ... ok
test_wrong_key_401 (tests.test_mock_platform_api.ServerStartupAuthTests.test_wrong_key_401) ... ok
test_create_and_duplicate_409 (tests.test_mock_platform_api.TaskCrudHttpTests.test_create_and_duplicate_409) ... C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 409: 'Conflict'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_create_validation (tests.test_mock_platform_api.TaskCrudHttpTests.test_create_validation) ... ok
test_detail_and_404 (tests.test_mock_platform_api.TaskCrudHttpTests.test_detail_and_404) ... ok
test_put_update_advances_updated_at (tests.test_mock_platform_api.TaskCrudHttpTests.test_put_update_advances_updated_at) ... ok
test_soft_delete (tests.test_mock_platform_api.TaskCrudHttpTests.test_soft_delete) ... ok
test_status_actions (tests.test_mock_platform_api.TaskCrudHttpTests.test_status_actions) ... ok
test_mode_combo_and_banner (tests.test_mock_platform_api.UiHttpSyncTests.test_mode_combo_and_banner) ... ok
test_ui_auto_sync_via_timer (tests.test_mock_platform_api.UiHttpSyncTests.test_ui_auto_sync_via_timer) ... ok
test_ui_manual_sync_via_http (tests.test_mock_platform_api.UiHttpSyncTests.test_ui_manual_sync_via_http) ... ok
test_ui_sync_error_shows_and_recovers (tests.test_mock_platform_api.UiHttpSyncTests.test_ui_sync_error_shows_and_recovers) ... 同步失败：kind=server reason=HTTP 500：服务内部错误（模拟故障注入）
ok
test_ui_test_connection_button_mock_http (tests.test_mock_platform_api.UiHttpSyncTests.test_ui_test_connection_button_mock_http) ... ok
test_window_uses_http_adapter (tests.test_mock_platform_api.UiHttpSyncTests.test_window_uses_http_adapter) ... ok

----------------------------------------------------------------------
Ran 57 tests in 61.201s

OK

```
