# TP-API-001 全量回归原始日志（394 项）

命令：`QT_QPA_PLATFORM=offscreen python -X utf8 -m unittest discover -s tests -v`（cwd=仓库根，Python 3.14.6）

原始输出（未删改）：

```
test_dialog_clear_config (test_api_sync.ApiConfigGuiTests.test_dialog_clear_config) ... ok
test_dialog_save_and_password_echo (test_api_sync.ApiConfigGuiTests.test_dialog_save_and_password_echo) ... ok
test_dialog_test_connection_no_fake_success (test_api_sync.ApiConfigGuiTests.test_dialog_test_connection_no_fake_success) ... ok
test_main_table_new_columns_and_external_search (test_api_sync.ApiConfigGuiTests.test_main_table_new_columns_and_external_search) ... ok
test_manual_sync_still_works_when_paused (test_api_sync.ApiConfigGuiTests.test_manual_sync_still_works_when_paused) ... ok
test_task_group_dialog_save (test_api_sync.ApiConfigGuiTests.test_task_group_dialog_save) ... ok
test_toggle_auto_sync_button (test_api_sync.ApiConfigGuiTests.test_toggle_auto_sync_button) ... ok
test_auto_sync_switch_persist (test_api_sync.ApiConfigTests.test_auto_sync_switch_persist) ... ok
test_clear_config (test_api_sync.ApiConfigTests.test_clear_config) ... ok
test_config_survives_restart (test_api_sync.ApiConfigTests.test_config_survives_restart) ... ok
test_corrupt_config_falls_back (test_api_sync.ApiConfigTests.test_corrupt_config_falls_back) ... API 配置 JSON 损坏，回退默认配置（不输出原文）
ok
test_default_config (test_api_sync.ApiConfigTests.test_default_config) ... ok
test_empty_key_blocks_real_sync (test_api_sync.ApiConfigTests.test_empty_key_blocks_real_sync) ... ok
test_invalid_url_rejected (test_api_sync.ApiConfigTests.test_invalid_url_rejected) ... ok
test_key_never_in_logs (test_api_sync.ApiConfigTests.test_key_never_in_logs) ... ok
test_mask_api_key (test_api_sync.ApiConfigTests.test_mask_api_key) ... ok
test_modify_config (test_api_sync.ApiConfigTests.test_modify_config) ... ok
test_record_sync_result (test_api_sync.ApiConfigTests.test_record_sync_result) ... ok
test_save_config (test_api_sync.ApiConfigTests.test_save_config) ... ok
test_test_connection_never_fakes_success (test_api_sync.ApiConfigTests.test_test_connection_never_fakes_success) ... ok
test_default_interval_30 (test_api_sync.AutoSyncTests.test_default_interval_30) ... ok
test_interval_change_clamped (test_api_sync.AutoSyncTests.test_interval_change_clamped) ... 同步间隔 1 秒低于下限，钳制为 5 秒
同步间隔 99999 秒高于上限，钳制为 3600 秒
ok
test_pause_resume_persist (test_api_sync.AutoSyncTests.test_pause_resume_persist) ... ok
test_worker_prevents_overlap (test_api_sync.AutoSyncTests.test_worker_prevents_overlap) ... ok
test_worker_stop_flag_blocks_new_sync (test_api_sync.AutoSyncTests.test_worker_stop_flag_blocks_new_sync) ... ok
test_display_name_format (test_api_sync.DisplayTests.test_display_name_format) ... ok
test_search_by_external_id (test_api_sync.DisplayTests.test_search_by_external_id) ... ok
test_sync_time_and_source_visible (test_api_sync.DisplayTests.test_sync_time_and_source_visible) ... ok
test_cancelled_terminal (test_api_sync.ExternalStatusTests.test_cancelled_terminal) ... ok
test_completed_terminal (test_api_sync.ExternalStatusTests.test_completed_terminal) ... ok
test_import_unknown_status_paused_with_note (test_api_sync.ExternalStatusTests.test_import_unknown_status_paused_with_note) ... ok
test_import_with_paused_status_not_schedulable (test_api_sync.ExternalStatusTests.test_import_with_paused_status_not_schedulable) ... ok
test_needs_review_not_overwritten (test_api_sync.ExternalStatusTests.test_needs_review_not_overwritten) ... ok
test_paused_blocks_scheduling (test_api_sync.ExternalStatusTests.test_paused_blocks_scheduling) ... ok
test_repeat_sync_applies_external_pause (test_api_sync.ExternalStatusTests.test_repeat_sync_applies_external_pause) ... ok
test_repeat_sync_stop_sending_protected (test_api_sync.ExternalStatusTests.test_repeat_sync_stop_sending_protected) ... ok
test_sending_stop_does_not_fake_cancel (test_api_sync.ExternalStatusTests.test_sending_stop_does_not_fake_cancel) ... ok
test_status_log_records_source_time_before_after (test_api_sync.ExternalStatusTests.test_status_log_records_source_time_before_after) ... ok
test_status_sync_error_keeps_original (test_api_sync.ExternalStatusTests.test_status_sync_error_keeps_original) ... 外部状态同步失败（任务 1 保留原状态 pending）：模拟落库失败
ok
test_stopped_blocks_scheduling (test_api_sync.ExternalStatusTests.test_stopped_blocks_scheduling) ... ok
test_terminal_not_overwritten (test_api_sync.ExternalStatusTests.test_terminal_not_overwritten) ... ok
test_unknown_status_safe_pause_and_log (test_api_sync.ExternalStatusTests.test_unknown_status_safe_pause_and_log) ... ok
test_fresh_db_seeds_config_keys (test_api_sync.MigrationV6Tests.test_fresh_db_seeds_config_keys) ... ok
test_future_version_rejected (test_api_sync.MigrationV6Tests.test_future_version_rejected) ... ok
test_reopen_idempotent (test_api_sync.MigrationV6Tests.test_reopen_idempotent) ... ok
test_v5_to_v6_zero_loss (test_api_sync.MigrationV6Tests.test_v5_to_v6_zero_loss) ... ok
test_v6_config_seed_not_overwrite (test_api_sync.MigrationV6Tests.test_v6_config_seed_not_overwrite) ... ok
test_empty_wxid_rejected (test_api_sync.NodeRuleSyncTests.test_empty_wxid_rejected) ... ok
test_exact_match_imported (test_api_sync.NodeRuleSyncTests.test_exact_match_imported) ... ok
test_mismatch_rejected (test_api_sync.NodeRuleSyncTests.test_mismatch_rejected) ... ok
test_mismatch_task_never_schedulable (test_api_sync.NodeRuleSyncTests.test_mismatch_task_never_schedulable) ... ok
test_null_wxid_rejected (test_api_sync.NodeRuleSyncTests.test_null_wxid_rejected) ... ok
test_sync_during_node_change_rejected (test_api_sync.NodeRuleSyncTests.test_sync_during_node_change_rejected) ... 同步导入拒绝：节点修改进行中，本批同步拒绝导入（修改完成后重新同步）（获取 1 条）
ok
test_unconfigured_node_rejects_all (test_api_sync.NodeRuleSyncTests.test_unconfigured_node_rejects_all) ... ok
test_whitespace_wxid_rejected (test_api_sync.NodeRuleSyncTests.test_whitespace_wxid_rejected) ... ok
test_batch_network_error_keeps_tasks (test_api_sync.SyncEngineTests.test_batch_network_error_keeps_tasks) ... 同步失败：kind=network reason=模拟网络中断
ok
test_concurrent_sync_no_duplicate (test_api_sync.SyncEngineTests.test_concurrent_sync_no_duplicate) ... ok
test_dedup_external_id (test_api_sync.SyncEngineTests.test_dedup_external_id) ... ok
test_external_task_standard_object (test_api_sync.SyncEngineTests.test_external_task_standard_object) ... ok
test_mock_normal_fetch_full_chain (test_api_sync.SyncEngineTests.test_mock_normal_fetch_full_chain) ... ok
test_raw_json_redacts_credentials (test_api_sync.SyncEngineTests.test_raw_json_redacts_credentials) ... ok
test_seven_statistics (test_api_sync.SyncEngineTests.test_seven_statistics) ... ok
test_single_bad_record_does_not_lose_batch (test_api_sync.SyncEngineTests.test_single_bad_record_does_not_lose_batch) ... ok
test_sync_interrupted_then_retry (test_api_sync.SyncEngineTests.test_sync_interrupted_then_retry) ... 同步失败：kind=network reason=中断
ok
test_sync_lock_busy_returns_skip (test_api_sync.SyncEngineTests.test_sync_lock_busy_returns_skip) ... ok
test_sync_result_recorded_to_config (test_api_sync.SyncEngineTests.test_sync_result_recorded_to_config) ... ok
test_config_survives_restart (test_api_sync.TaskGroupTests.test_config_survives_restart) ... ok
test_disable_enable (test_api_sync.TaskGroupTests.test_disable_enable) ... ok
test_disabled_mapping_safe (test_api_sync.TaskGroupTests.test_disabled_mapping_safe) ... ok
test_explicit_mapping_structure_reserved (test_api_sync.TaskGroupTests.test_explicit_mapping_structure_reserved) ... ok
test_missing_mapping_safe (test_api_sync.TaskGroupTests.test_missing_mapping_safe) ... ok
test_modify_group_name (test_api_sync.TaskGroupTests.test_modify_group_name) ... ok
test_original_group_name_preserved_on_import (test_api_sync.TaskGroupTests.test_original_group_name_preserved_on_import) ... ok
test_save_group_name (test_api_sync.TaskGroupTests.test_save_group_name) ... ok
test_connections_closed_after_operations (test_core.ConnectionTests.test_connections_closed_after_operations) ... 调度门控：节点状态=unconfigured，未配置有效节点 wxid，本轮不执行任何任务
ok
test_create_and_read_task (test_core.CoreTests.test_create_and_read_task) ... ok
test_missing_external_id_skipped (test_core.CoreTests.test_missing_external_id_skipped) ... ok
test_mock_sender_is_explicitly_simulated (test_core.CoreTests.test_mock_sender_is_explicitly_simulated) ... ok
test_scheduler_processes_due_task (test_core.CoreTests.test_scheduler_processes_due_task) ... ok
test_sync_deduplicates_external_id (test_core.CoreTests.test_sync_deduplicates_external_id) ... ok
test_update_preserves_status_source_external_id (test_core.EditPreserveTests.test_update_preserves_status_source_external_id) ... ok
test_fresh_db_gets_version (test_core.MigrationTests.test_fresh_db_gets_version) ... ok
test_future_version_rejected (test_core.MigrationTests.test_future_version_rejected) ... ok
test_idempotent_reopen (test_core.MigrationTests.test_idempotent_reopen) ... ok
test_legacy_db_upgraded_data_preserved (test_core.MigrationTests.test_legacy_db_upgraded_data_preserved) ... ok
test_failed_send_sets_failed_and_logs (test_core.SchedulerGuardTests.test_failed_send_sets_failed_and_logs) ... ok
test_run_due_idempotent (test_core.SchedulerGuardTests.test_run_due_idempotent) ... ok
test_set_status_if_pending_conditional (test_core.SchedulerGuardTests.test_set_status_if_pending_conditional) ... ok
test_clamp_invalid_values (test_core.SettingsTests.test_clamp_invalid_values) ... 同步间隔 0 秒低于下限，钳制为 5 秒
同步间隔 -10 秒低于下限，钳制为 5 秒
同步间隔 99999 秒高于上限，钳制为 3600 秒
同步间隔非法（'abc'），回退默认 30 秒
同步间隔非法（None），回退默认 30 秒
ok
test_default_interval (test_core.SettingsTests.test_default_interval) ... ok
test_set_and_persist (test_core.SettingsTests.test_set_and_persist) ... ok
test_bad_record_does_not_drop_batch (test_core.SyncAdapterTests.test_bad_record_does_not_drop_batch) ... ok
test_mock_sync_inserts_and_marks_simulated (test_core.SyncAdapterTests.test_mock_sync_inserts_and_marks_simulated) ... ok
test_non_list_response_is_format_error (test_core.SyncAdapterTests.test_non_list_response_is_format_error) ... 同步失败：适配器返回数据不是列表
ok
test_sync_error_kinds_reported (test_core.SyncAdapterTests.test_sync_error_kinds_reported) ... 同步失败：kind=network reason=模拟network错误
同步失败：kind=auth reason=模拟auth错误
同步失败：kind=server reason=模拟server错误
ok
test_sync_now_without_adapter_stays_placeholder (test_core.SyncAdapterTests.test_sync_now_without_adapter_stays_placeholder) ... ok
test_due_boundary_inclusive (test_core.TimeConventionTests.test_due_boundary_inclusive) ... ok
test_future_task_not_executed (test_core.TimeConventionTests.test_future_task_not_executed) ... ok
test_import_rejects_bad_time_as_failed (test_core.TimeConventionTests.test_import_rejects_bad_time_as_failed) ... ok
test_normalize_accepts_space_format (test_core.TimeConventionTests.test_normalize_accepts_space_format) ... ok
test_normalize_rejects_bad_values (test_core.TimeConventionTests.test_normalize_rejects_bad_values) ... ok
test_add_task_via_dialog (test_gui.MainWindowTests.test_add_task_via_dialog) ... ok
test_background_schedule_ui_responsive (test_gui.MainWindowTests.test_background_schedule_ui_responsive)
后台调度执行时 GUI 事件循环仍可处理事件（不冻结）。 ... ok
test_delete_normal_with_confirm (test_gui.MainWindowTests.test_delete_normal_with_confirm) ... ok
test_delete_sending_blocked_with_prompt (test_gui.MainWindowTests.test_delete_sending_blocked_with_prompt) ... ok
test_edit_race_latest_status_backfill (test_gui.MainWindowTests.test_edit_race_latest_status_backfill)
对话框打开期间任务被后台完成：保存时用最新状态回填，不覆盖为旧状态。 ... ok
test_edit_sending_blocked_with_prompt (test_gui.MainWindowTests.test_edit_sending_blocked_with_prompt) ... ok
test_edit_task_normal (test_gui.MainWindowTests.test_edit_task_normal) ... ok
test_manual_sync_shows_result (test_gui.MainWindowTests.test_manual_sync_shows_result) ... ok
test_search_and_status_filter (test_gui.MainWindowTests.test_search_and_status_filter) ... ok
test_settings_save_updates_interval (test_gui.MainWindowTests.test_settings_save_updates_interval) ... ok
test_window_starts_and_shows_task (test_gui.MainWindowTests.test_window_starts_and_shows_task) ... ok
test_change_node_requires_confirm_and_sweeps (test_gui.NodeConfigDialogTests.test_change_node_requires_confirm_and_sweeps)
修改节点走二次确认；确认后不匹配未完成任务停止执行（历史保留）。 ... ok
test_node_cannot_be_disabled_via_dialog (test_gui.NodeConfigDialogTests.test_node_cannot_be_disabled_via_dialog)
当前节点不可停用：对话框启停操作被服务层拒绝并提示。 ... ok
test_pending_confirm_selection_via_dialog (test_gui.NodeConfigDialogTests.test_pending_confirm_selection_via_dialog)
待确认状态：列表选定历史账号并二次确认后恢复 configured。 ... ok
test_six_columns_two_states (test_gui.NodeConfigDialogTests.test_six_columns_two_states) ... ok
test_unconfigured_shows_prompt_and_configure_entry (test_gui.NodeConfigDialogTests.test_unconfigured_shows_prompt_and_configure_entry)
未配置：明显提示 + 首次配置入口生效（持久化）。 ... ok
test_normal_close_threads_finished (test_gui.ShutdownTests.test_normal_close_threads_finished) ... ok
test_shutdown_retry_limit_keeps_window (test_gui.ShutdownTests.test_shutdown_retry_limit_keeps_window)
多次重试仍超时：达到上限后停止重试并保持窗口，明确提示，不 terminate。 ... 后台线程 100 毫秒内未结束（不强制终止，等待调用方重试收尾）
后台线程 100 毫秒内未结束（不强制终止，等待调用方重试收尾）
后台线程 100 毫秒内未结束（不强制终止，等待调用方重试收尾）
后台线程 100 毫秒内未结束（不强制终止，等待调用方重试收尾）
ok
test_stopping_flag_blocks_new_runs (test_gui.ShutdownTests.test_stopping_flag_blocks_new_runs)
停止标志置位后，排队的触发不再启动新任务。 ... ok
test_timeout_close_keeps_window_and_recovers (test_gui.ShutdownTests.test_timeout_close_keeps_window_and_recovers)
慢任务导致等待超时：close 被拒绝、窗口存活、线程未被杀；任务结束后重试收尾成功。 ... 后台线程 200 毫秒内未结束（不强制终止，等待调用方重试收尾）
ok
test_clear_config_clears_cursor (test_mock_platform_api.ApiModeAndConnectionTests.test_clear_config_clears_cursor) ... ok
test_default_mode_mock_and_real_rejected (test_mock_platform_api.ApiModeAndConnectionTests.test_default_mode_mock_and_real_rejected) ... ok
test_key_never_in_logs_during_mock_connection (test_mock_platform_api.ApiModeAndConnectionTests.test_key_never_in_logs_during_mock_connection) ... ok
test_legacy_test_connection_still_no_fake_success (test_mock_platform_api.ApiModeAndConnectionTests.test_legacy_test_connection_still_no_fake_success) ... ok
test_real_adapter_placeholder_rejects (test_mock_platform_api.ApiModeAndConnectionTests.test_real_adapter_placeholder_rejects) ... ok
test_test_mock_connection_ok (test_mock_platform_api.ApiModeAndConnectionTests.test_test_mock_connection_ok) ... ok
test_test_mock_connection_unconfigured (test_mock_platform_api.ApiModeAndConnectionTests.test_test_mock_connection_unconfigured) ... ok
test_test_mock_connection_wrong_key (test_mock_platform_api.ApiModeAndConnectionTests.test_test_mock_connection_wrong_key) ... C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 401: 'Unauthorized'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_content_change_sending_protected (test_mock_platform_api.DedupAndChangeTests.test_content_change_sending_protected) ... ok
test_content_change_updated (test_mock_platform_api.DedupAndChangeTests.test_content_change_updated) ... ok
test_dedup_via_duplicate_incremental_fault (test_mock_platform_api.DedupAndChangeTests.test_dedup_via_duplicate_incremental_fault) ... ok
test_external_status_change_sync (test_mock_platform_api.DedupAndChangeTests.test_external_status_change_sync) ... ok
test_multiple_sync_consistency (test_mock_platform_api.DedupAndChangeTests.test_multiple_sync_consistency) ... ok
test_sqlite_persistence_reopen (test_mock_platform_api.DedupAndChangeTests.test_sqlite_persistence_reopen) ... ok
test_wxid_change_not_bypass_node_rule (test_mock_platform_api.DedupAndChangeTests.test_wxid_change_not_bypass_node_rule) ... ok
test_401_auth (test_mock_platform_api.FaultInjectionTests.test_401_auth) ... 同步失败：kind=auth reason=HTTP 401：API Key 错误（模拟故障注入）
ok
test_403_auth (test_mock_platform_api.FaultInjectionTests.test_403_auth) ... 同步失败：kind=auth reason=HTTP 403：权限不足（模拟故障注入）
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 403: 'Forbidden'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_404_server (test_mock_platform_api.FaultInjectionTests.test_404_server) ... 同步失败：kind=server reason=HTTP 404：任务不存在（模拟故障注入）
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 404: 'Not Found'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_429_server (test_mock_platform_api.FaultInjectionTests.test_429_server) ... 同步失败：kind=server reason=HTTP 429：请求频率超限（模拟故障注入）
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 429: 'Too Many Requests'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_500_server (test_mock_platform_api.FaultInjectionTests.test_500_server) ... 同步失败：kind=server reason=HTTP 500：服务内部错误（模拟故障注入）
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 500: 'Internal Server Error'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_503_server (test_mock_platform_api.FaultInjectionTests.test_503_server) ... 同步失败：kind=server reason=HTTP 503：服务暂时不可用（模拟故障注入）
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 503: 'Service Unavailable'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_bad_json_format (test_mock_platform_api.FaultInjectionTests.test_bad_json_format) ... 同步失败：kind=format reason=服务端返回非法 JSON（无法解析）
ok
test_fault_recovery_next_sync_ok (test_mock_platform_api.FaultInjectionTests.test_fault_recovery_next_sync_ok) ... 同步失败：kind=server reason=HTTP 500：服务内部错误（模拟故障注入）
ok
test_incomplete_page_no_crash (test_mock_platform_api.FaultInjectionTests.test_incomplete_page_no_crash) ... ok
test_missing_field_batch_not_lost (test_mock_platform_api.FaultInjectionTests.test_missing_field_batch_not_lost) ... ok
test_network_timeout (test_mock_platform_api.FaultInjectionTests.test_network_timeout) ... ok
test_sync_failure_preserves_existing_tasks (test_mock_platform_api.FaultInjectionTests.test_sync_failure_preserves_existing_tasks) ... 同步失败：kind=server reason=HTTP 500：服务内部错误（模拟故障注入）
ok
test_unreachable_server_network_error (test_mock_platform_api.FaultInjectionTests.test_unreachable_server_network_error) ... 同步失败：kind=network reason=网络错误：[WinError 10061] 由于目标计算机积极拒绝，无法连接。
ok
test_bad_updated_since_400 (test_mock_platform_api.IncrementalSyncTests.test_bad_updated_since_400) ... C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 400: 'Bad Request'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_cursor_persisted_and_incremental_second_sync (test_mock_platform_api.IncrementalSyncTests.test_cursor_persisted_and_incremental_second_sync) ... ok
test_failed_sync_keeps_cursor (test_mock_platform_api.IncrementalSyncTests.test_failed_sync_keeps_cursor) ... 同步失败：kind=server reason=HTTP 500：服务内部错误（模拟故障注入）
ok
test_incremental_picks_up_new_task (test_mock_platform_api.IncrementalSyncTests.test_incremental_picks_up_new_task) ... ok
test_updated_since_strict_greater (test_mock_platform_api.IncrementalSyncTests.test_updated_since_strict_greater) ... ok
test_exact_match_only_no_fuzzy (test_mock_platform_api.NodeRuleAndFieldTests.test_exact_match_only_no_fuzzy) ... ok
test_full_sync_wxid_filtering (test_mock_platform_api.NodeRuleAndFieldTests.test_full_sync_wxid_filtering) ... ok
test_initial_external_status_mapping (test_mock_platform_api.NodeRuleAndFieldTests.test_initial_external_status_mapping) ... ok
test_timezone_converted_to_local_naive (test_mock_platform_api.NodeRuleAndFieldTests.test_timezone_converted_to_local_naive) ... ok
test_page_param_validation (test_mock_platform_api.PaginationTests.test_page_param_validation) ... ok
test_three_pages_and_adapter_aggregation (test_mock_platform_api.PaginationTests.test_three_pages_and_adapter_aggregation) ... ok
test_adapter_health_check_ok_and_wording (test_mock_platform_api.ServerStartupAuthTests.test_adapter_health_check_ok_and_wording) ... ok
test_adapter_health_check_wrong_key (test_mock_platform_api.ServerStartupAuthTests.test_adapter_health_check_wrong_key) ... ok
test_correct_key_lists_26_tasks (test_mock_platform_api.ServerStartupAuthTests.test_correct_key_lists_26_tasks) ... ok
test_missing_key_401 (test_mock_platform_api.ServerStartupAuthTests.test_missing_key_401) ... ok
test_server_starts_and_health (test_mock_platform_api.ServerStartupAuthTests.test_server_starts_and_health) ... ok
test_wrong_key_401 (test_mock_platform_api.ServerStartupAuthTests.test_wrong_key_401) ... ok
test_create_and_duplicate_409 (test_mock_platform_api.TaskCrudHttpTests.test_create_and_duplicate_409) ... C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 409: 'Conflict'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_create_validation (test_mock_platform_api.TaskCrudHttpTests.test_create_validation) ... ok
test_detail_and_404 (test_mock_platform_api.TaskCrudHttpTests.test_detail_and_404) ... ok
test_put_update_advances_updated_at (test_mock_platform_api.TaskCrudHttpTests.test_put_update_advances_updated_at) ... ok
test_soft_delete (test_mock_platform_api.TaskCrudHttpTests.test_soft_delete) ... ok
test_status_actions (test_mock_platform_api.TaskCrudHttpTests.test_status_actions) ... ok
test_mode_combo_and_banner (test_mock_platform_api.UiHttpSyncTests.test_mode_combo_and_banner) ... ok
test_ui_auto_sync_via_timer (test_mock_platform_api.UiHttpSyncTests.test_ui_auto_sync_via_timer) ... ok
test_ui_manual_sync_via_http (test_mock_platform_api.UiHttpSyncTests.test_ui_manual_sync_via_http) ... ok
test_ui_sync_error_shows_and_recovers (test_mock_platform_api.UiHttpSyncTests.test_ui_sync_error_shows_and_recovers) ... 同步失败：kind=server reason=HTTP 500：服务内部错误（模拟故障注入）
ok
test_ui_test_connection_button_mock_http (test_mock_platform_api.UiHttpSyncTests.test_ui_test_connection_button_mock_http) ... ok
test_window_uses_http_adapter (test_mock_platform_api.UiHttpSyncTests.test_window_uses_http_adapter) ... ok
test_T18_direct_send_cannot_bypass (test_node_rule.GuardedSenderTest.test_T18_direct_send_cannot_bypass)
T18 直接调用发送服务（GuardedSender）仍不能绕过节点校验。 ... 发送守卫拒绝：wxid='wxid_002'，原因=任务 wxid 与本机节点不一致：任务=wxid_002，节点=wxid_001（精确匹配，拒绝）
发送守卫拒绝：wxid=''，原因=任务 wxid 为空（含 NULL/纯空格），拒绝接收与执行（单机单节点规则）
发送守卫拒绝：wxid='   '，原因=任务 wxid 为空（含 NULL/纯空格），拒绝接收与执行（单机单节点规则）
发送守卫拒绝：wxid=None，原因=任务 wxid 为空（含 NULL/纯空格），拒绝接收与执行（单机单节点规则）
ok
test_guarded_unconfigured_rejects (test_node_rule.GuardedSenderTest.test_guarded_unconfigured_rejects) ... 发送守卫拒绝：wxid='wxid_001'，原因=本机未配置节点 wxid；请先完成节点配置（配置前禁止导入与执行任务）
ok
test_scheduler_default_uses_guarded (test_node_rule.GuardedSenderTest.test_scheduler_default_uses_guarded)
生产组装：TaskScheduler 默认 sender 为 GuardedSender（最后一道保护）。 ... ok
test_T14_single_account_migrated (test_node_rule.MigrationV3.test_T14_single_account_migrated)
T14 历史仅一个账号：安全迁移为节点，信息保留，历史任务/日志零丢失，日志可追踪。 ... ok
test_T15_multi_accounts_pending (test_node_rule.MigrationV3.test_T15_multi_accounts_pending)
T15 历史多账号：待确认、不擅自选择、不删除、暂停执行；选定后恢复。 ... 迁移 v2→v3：历史 3 个账号→待确认状态，任务执行暂停，需用户选定唯一节点
ok
test_fresh_db_unconfigured (test_node_rule.MigrationV3.test_fresh_db_unconfigured)
全新库：节点未配置（空库补播），禁止执行前态。 ... ok
test_migration_failure_rolls_back (test_node_rule.MigrationV3.test_migration_failure_rolls_back)
迁移失败回滚：触发器注入 app_settings 写入失败 → 版本与数据全部回滚。 ... ok
test_migration_idempotent_reopen (test_node_rule.MigrationV3.test_migration_idempotent_reopen)
重复打开不重复迁移、不覆盖用户后来的配置。 ... ok
test_v0_legacy_chain_to_current (test_node_rule.MigrationV3.test_v0_legacy_chain_to_current)
v0 旧库（0.1.0）逐级迁移到当前版本（0.1.5=v4），数据保留、节点未配置。 ... ok
test_zero_accounts_unconfigured (test_node_rule.MigrationV3.test_zero_accounts_unconfigured)
情况 A：历史库无账号 → 未配置，提示配置前禁止执行。 ... ok
test_two_processes_claim_regression (test_node_rule.MultiProcessRegression.test_two_processes_claim_regression)
多进程认领回归：节点规则不影响数据层原子认领（_claim_worker 原样）。 ... C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\case.py:615: ResourceWarning: unclosed file <_io.BufferedReader name=6>
  result = method()
ResourceWarning: Enable tracemalloc to get the object allocation traceback
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\case.py:615: ResourceWarning: unclosed file <_io.BufferedReader name=5>
  result = method()
ResourceWarning: Enable tracemalloc to get the object allocation traceback
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\case.py:615: ResourceWarning: unclosed file <_io.BufferedReader name=4>
  result = method()
ResourceWarning: Enable tracemalloc to get the object allocation traceback
C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\unittest\case.py:615: ResourceWarning: unclosed file <_io.BufferedReader name=3>
  result = method()
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_T13_revalidate_after_change (test_node_rule.NodeChangeSafety.test_T13_revalidate_after_change)
T13 修改节点后旧任务重新校验：不匹配停止、匹配保留、历史不动、不删除。 ... ok
test_sending_not_touched_by_sweep (test_node_rule.NodeChangeSafety.test_sending_not_touched_by_sweep)
节点修改清扫绝不改写 sending 任务（原并发保护）。 ... ok
test_sweep_concurrent_with_claim (test_node_rule.NodeChangeSafety.test_sweep_concurrent_with_claim)
清扫与认领并发：条件 UPDATE 原子，sending 不被误改，无异常。 ... ok
test_T02_configure_success (test_node_rule.NodeConfig.test_T02_configure_success)
T02 配置 wxid_001 成功，持久化（T16 重启仍有效）。 ... ok
test_T03_second_node_rejected (test_node_rule.NodeConfig.test_T03_second_node_rejected)
T03 已配置后再添加 wxid_002 拒绝（单节点约束，服务层）。 ... ok
test_change_log_records_before_after (test_node_rule.NodeConfig.test_change_log_records_before_after)
变更日志含前后 wxid/时间/操作/结果，无凭据字段。 ... ok
test_change_node_requires_configured (test_node_rule.NodeConfig.test_change_node_requires_configured) ... ok
test_concurrent_configure_only_one_wins (test_node_rule.NodeConfig.test_concurrent_configure_only_one_wins)
多线程并发配置：仅一个成功，其余明确拒绝，最终单节点。 ... ok
test_configure_strips_and_rejects_empty (test_node_rule.NodeConfig.test_configure_strips_and_rejects_empty)
节点 wxid 去首尾空格；空/纯空格拒绝。 ... ok
test_node_cannot_be_disabled (test_node_rule.NodeConfig.test_node_cannot_be_disabled)
禁止停用当前节点（防隐式停摆）；非节点档案可启停。 ... ok
test_T01_unconfigured_no_execution (test_node_rule.SchedulerGuard.test_T01_unconfigured_no_execution)
T01 未配置节点：调度不执行任何任务、不调用 sender。 ... 调度门控：节点状态=unconfigured，未配置有效节点 wxid，本轮不执行任何任务
ok
test_T09_matching_executes (test_node_rule.SchedulerGuard.test_T09_matching_executes) ... ok
test_T10_mismatch_no_send (test_node_rule.SchedulerGuard.test_T10_mismatch_no_send)
T10 不匹配任务：不调用 sender.send，failed 终态记明确原因，不循环。 ... 任务 1 账号匹配失败：任务 wxid 与本机节点不一致：任务=wxid_002，节点=wxid_001（精确匹配，拒绝）
ok
test_T11_empty_wxid_no_send (test_node_rule.SchedulerGuard.test_T11_empty_wxid_no_send)
T11 空 wxid 任务：不调用 sender（0.1.3 兼容放行已废除）。 ... 任务 1 账号匹配失败：任务 wxid 为空（含 NULL/纯空格），拒绝接收与执行（单机单节点规则）
任务 2 账号匹配失败：任务 wxid 为空（含 NULL/纯空格），拒绝接收与执行（单机单节点规则）
ok
test_T12_unconfigured_scheduler_gate (test_node_rule.SchedulerGuard.test_T12_unconfigured_scheduler_gate)
T12 未配置节点启动调度：入口门控返回空，不认领不发送。 ... 调度门控：节点状态=unconfigured，未配置有效节点 wxid，本轮不执行任何任务
ok
test_node_changed_mid_flight_recheck (test_node_rule.SchedulerGuard.test_node_changed_mid_flight_recheck)
认领后节点被改：send 前再验拒绝，不发送、failed 终态。 ... 任务 1 账号匹配失败：任务 wxid 与本机节点不一致：任务=wxid_001，节点=wxid_999（精确匹配，拒绝）
ok
test_pending_confirm_gate (test_node_rule.SchedulerGuard.test_pending_confirm_gate) ... 调度门控：节点状态=pending_confirm，未配置有效节点 wxid，本轮不执行任何任务
ok
test_T04_matching_imported (test_node_rule.SyncFilter.test_T04_matching_imported) ... ok
test_T05_mismatch_rejected (test_node_rule.SyncFilter.test_T05_mismatch_rejected) ... ok
test_T06_T07_empty_null_spaces_rejected (test_node_rule.SyncFilter.test_T06_T07_empty_null_spaces_rejected) ... ok
test_concurrent_sync_filter (test_node_rule.SyncFilter.test_concurrent_sync_filter)
并发同步过滤：8 线程混合匹配/不匹配/空 wxid，仅匹配任务入库且无异常。 ... ok
test_exact_match_no_case_folding (test_node_rule.SyncFilter.test_exact_match_no_case_folding)
精确匹配：大小写/包含/前后空格差异不得放行（任务侧 strip 后仍须全等）。 ... ok
test_format_error_kind_preserved (test_node_rule.SyncFilter.test_format_error_kind_preserved)
时间格式错误仍计 failed/kind=format（wxid 校验在时间校验之后）。 ... ok
test_missing_wxid_key_rejected (test_node_rule.SyncFilter.test_missing_wxid_key_rejected) ... ok
test_pending_confirm_blocks_import (test_node_rule.SyncFilter.test_pending_confirm_blocks_import) ... ok
test_stats_legacy_fields_compat (test_node_rule.SyncFilter.test_stats_legacy_fields_compat)
保留 inserted/skipped 兼容字段；新统计不匹配/空值独立计数。 ... ok
test_unconfigured_blocks_import (test_node_rule.SyncFilter.test_unconfigured_blocks_import)
未配置节点：不允许导入可执行任务（全部拒绝，明确统计）。 ... ok
test_T08_manual_mismatch_rejected (test_node_rule.TaskServiceGuard.test_T08_manual_mismatch_rejected) ... ok
test_T17_other_entry_cannot_bypass (test_node_rule.TaskServiceGuard.test_T17_other_entry_cannot_bypass)
T17 通过 update 入口把任务改成不匹配 wxid 同样被拒。 ... ok
test_manual_empty_rejected (test_node_rule.TaskServiceGuard.test_manual_empty_rejected) ... ok
test_manual_matching_allowed (test_node_rule.TaskServiceGuard.test_manual_matching_allowed) ... ok
test_manual_unconfigured_rejected (test_node_rule.TaskServiceGuard.test_manual_unconfigured_rejected) ... ok
test_update_sending_check_first (test_node_rule.TaskServiceGuard.test_update_sending_check_first)
sending 保护优先于 wxid 校验（0.1.3 文案保留）。 ... ok
test_add_and_update (test_reliability.AccountTests.test_add_and_update) ... ok
test_add_empty_or_duplicate_rejected (test_reliability.AccountTests.test_add_empty_or_duplicate_rejected) ... ok
test_empty_wxid_task_rejected_no_send (test_reliability.AccountTests.test_empty_wxid_task_rejected_no_send) ... 任务 1 账号匹配失败：任务 wxid 为空（含 NULL/纯空格），拒绝接收与执行（单机单节点规则）
ok
test_match_empty_wxid_rejected (test_reliability.AccountTests.test_match_empty_wxid_rejected) ... ok
test_match_success (test_reliability.AccountTests.test_match_success) ... ok
test_match_unregistered_fails_explicitly (test_reliability.AccountTests.test_match_unregistered_fails_explicitly) ... ok
test_scheduler_disabled_account_fails_no_send (test_reliability.AccountTests.test_scheduler_disabled_account_fails_no_send) ... 任务 1 账号匹配失败：账号已停用：wx_a
ok
test_scheduler_registered_account_succeeds (test_reliability.AccountTests.test_scheduler_registered_account_succeeds) ... ok
test_scheduler_unregistered_wxid_fails_no_send (test_reliability.AccountTests.test_scheduler_unregistered_wxid_fails_no_send) ... 任务 1 账号匹配失败：任务 wxid 与本机节点不一致：任务=wx_none，节点=wx_node（精确匹配，拒绝）
ok
test_set_enabled_and_list (test_reliability.AccountTests.test_set_enabled_and_list) ... ok
test_update_to_existing_wxid_rejected (test_reliability.AccountTests.test_update_to_existing_wxid_rejected) ... ok
test_reentrant_guard (test_reliability.BackgroundSafetyTests.test_reentrant_guard) ... 调度跳过：上一轮 run_due 尚未结束
ok
test_scheduler_runs_in_worker_thread (test_reliability.BackgroundSafetyTests.test_scheduler_runs_in_worker_thread) ... ok
test_sync_and_schedule_concurrent_no_loss (test_reliability.BackgroundSafetyTests.test_sync_and_schedule_concurrent_no_loss)
同步与调度在不同线程并发运行：无异常、无重复、结果一致。 ... ok
test_claim_future_task_fails (test_reliability.ClaimTests.test_claim_future_task_fails) ... ok
test_claim_only_once (test_reliability.ClaimTests.test_claim_only_once) ... ok
test_concurrent_claim_single_winner (test_reliability.ClaimTests.test_concurrent_claim_single_winner)
多线程（各自独立连接）同抢一个任务：只有一个认领成功。 ... ok
test_finalize_rejects_stale_token (test_reliability.ClaimTests.test_finalize_rejects_stale_token)
认领凭据不符（任务已被恢复接管）时终态写入失败，不覆盖新状态。 ... ok
test_two_schedulers_no_duplicate_send (test_reliability.ClaimTests.test_two_schedulers_no_duplicate_send)
两个调度器实例（模拟多程序实例）先后扫描：任务只发送一次、日志仅一条。 ... ok
test_v0_db_upgrade_to_v2_preserves_data (test_reliability.MigrationV2Tests.test_v0_db_upgrade_to_v2_preserves_data) ... ok
test_v1_db_upgrade_preserves_data (test_reliability.MigrationV2Tests.test_v1_db_upgrade_preserves_data) ... ok
test_recent_sending_not_touched (test_reliability.RecoveryTests.test_recent_sending_not_touched) ... ok
test_recovery_never_auto_resends (test_reliability.RecoveryTests.test_recovery_never_auto_resends)
0.1.5 适配（豁免表 A 类，原 test_recovery_then_retry_succeeds）： ... 任务 1 认领超时，转 needs_review 等待人工核验（不自动重发）
ok
test_stale_sending_at_limit_also_needs_review (test_reliability.RecoveryTests.test_stale_sending_at_limit_also_needs_review)
0.1.5 适配（豁免表 A 类，原 test_stale_sending_at_limit_recovered_to_failed）： ... 任务 1 认领超时，转 needs_review 等待人工核验（不自动重发）
ok
test_stale_sending_recovered_to_needs_review (test_reliability.RecoveryTests.test_stale_sending_recovered_to_needs_review)
0.1.5 适配（豁免表 A 类，原 test_stale_sending_recovered_to_retry_wait）： ... 任务 1 认领超时，转 needs_review 等待人工核验（不自动重发）
ok
test_linear_backoff_growth (test_reliability.RetryTests.test_linear_backoff_growth) ... ok
test_retry_limit_reaches_final_failed (test_reliability.RetryTests.test_retry_limit_reaches_final_failed) ... ok
test_retry_wait_then_success (test_reliability.RetryTests.test_retry_wait_then_success) ... ok
test_search_by_status_and_keywords (test_reliability.SearchFilterTests.test_search_by_status_and_keywords) ... ok
test_clamp_and_invalid (test_reliability.SettingsV2Tests.test_clamp_and_invalid) ... 最大重试次数非法（'abc'），回退默认 3
ok
test_defaults_and_persistence (test_reliability.SettingsV2Tests.test_defaults_and_persistence) ... ok
test_ensure_app_defaults_not_overwrite (test_reliability.SettingsV2Tests.test_ensure_app_defaults_not_overwrite) ... ok
test_failure_without_retry_setting_is_final (test_reliability.StateMachineTests.test_failure_without_retry_setting_is_final)
兼容语义：未配置 max_retries（=0）时失败直接终态（0.1.1 行为保留）。 ... ok
test_non_retryable_error_is_final_even_with_retries (test_reliability.StateMachineTests.test_non_retryable_error_is_final_even_with_retries) ... ok
test_success_flow (test_reliability.StateMachineTests.test_success_flow) ... ok
test_concurrent_import_no_duplicates (test_reliability.SyncRepeatTests.test_concurrent_import_no_duplicates) ... ok
test_repeated_sync_no_duplicates (test_reliability.SyncRepeatTests.test_repeated_sync_no_duplicates) ... ok
test_authorize_grant_snapshot_and_idempotency_key (test_send_safety.AuthorizationIdempotencyTests.test_authorize_grant_snapshot_and_idempotency_key) ... ok
test_authorize_rejected_during_node_change_lock (test_send_safety.AuthorizationIdempotencyTests.test_authorize_rejected_during_node_change_lock) ... ok
test_authorize_rejects_mismatched_and_empty_wxid (test_send_safety.AuthorizationIdempotencyTests.test_authorize_rejects_mismatched_and_empty_wxid) ... ok
test_authorize_rejects_unconfigured_node (test_send_safety.AuthorizationIdempotencyTests.test_authorize_rejects_unconfigured_node) ... ok
test_authorize_transaction_rollback_on_fault (test_send_safety.AuthorizationIdempotencyTests.test_authorize_transaction_rollback_on_fault)
注入执行记录 INSERT 故障：授权整体失败，不残留半授权（无执行记录、无租约）。 ... ok
test_duplicate_attempt_authorization_rejected (test_send_safety.AuthorizationIdempotencyTests.test_duplicate_attempt_authorization_rejected)
同一任务同一执行序号重复调度：UNIQUE(task_id,attempt) 拒绝，不产生第二条记录。 ... ok
test_first_execution_attempt_is_one (test_send_safety.AuthorizationIdempotencyTests.test_first_execution_attempt_is_one)
首次执行：执行序号从 1 开始，与重试计数解耦（复审 P0-1）。 ... ok
test_inflight_unique_rejects_second_execution (test_send_safety.AuthorizationIdempotencyTests.test_inflight_unique_rejects_second_execution)
在途唯一索引：前一执行未终结时，即使新分配的执行序号不同也不允许第二个在途授权。 ... ok
test_multiprocess_schedulers_single_execution (test_send_safety.ConcurrentSendTests.test_multiprocess_schedulers_single_execution)
两个独立 Python 进程各跑一轮完整调度：只发送一次、执行记录唯一。 ... ok
test_multithread_schedulers_single_send (test_send_safety.ConcurrentSendTests.test_multithread_schedulers_single_send) ... ok
test_crash_leftover_recovered_to_needs_review_with_lease_release (test_send_safety.CrashRecoverySafetyTests.test_crash_leftover_recovered_to_needs_review_with_lease_release) ... 任务 1 认领超时，转 needs_review 等待人工核验（不自动重发）
ok
test_needs_review_never_auto_claimed (test_send_safety.CrashRecoverySafetyTests.test_needs_review_never_auto_claimed) ... 任务 1 认领超时，转 needs_review 等待人工核验（不自动重发）
ok
test_stale_change_lock_cleaned_fresh_lock_kept (test_send_safety.CrashRecoverySafetyTests.test_stale_change_lock_cleaned_fresh_lock_kept) ... 清除崩溃遗留的节点修改锁（持有超时），恢复调度
ok
test_concurrent_authorize_distinct_attempts (test_send_safety.Fix01ConservativeProtectionTests.test_concurrent_authorize_distinct_attempts)
两个调度器（线程）并发对同一任务授权：事务内序号分配+唯一约束， ... ok
test_concurrent_node_change_and_scheduling (test_send_safety.Fix01ConservativeProtectionTests.test_concurrent_node_change_and_scheduling)
多线程同时修改节点与调度：修改锁互斥+安全回队，零重复发送、 ... ok
test_confirm_not_sent_blocked_while_executor_alive (test_send_safety.Fix01ConservativeProtectionTests.test_confirm_not_sent_blocked_while_executor_alive)
执行者仍存活（心跳新鲜）：确认未发送被拒绝，任务保持 needs_review， ... ok
test_confirm_sent_blocked_while_executor_alive (test_send_safety.Fix01ConservativeProtectionTests.test_confirm_sent_blocked_while_executor_alive)
执行者仍存活：确认已发送同样被拒绝（不得置终态并关闭在途执行记录）。 ... ok
test_long_send_over_timeout_no_second_send (test_send_safety.Fix01ConservativeProtectionTests.test_long_send_over_timeout_no_second_send)
发送执行时间超过超时阈值但执行者存活（心跳续租）：恢复扫描不接管、 ... ok
test_node_change_rejection_no_invalid_execution_records (test_send_safety.Fix01ConservativeProtectionTests.test_node_change_rejection_no_invalid_execution_records)
节点修改期间授权拒绝：安全回队 pending，不产生任何执行记录/租约， ... 任务 2 账号匹配失败：任务 wxid 与本机节点不一致：任务=wx_other，节点=wx_node（精确匹配，拒绝）
ok
test_review_close_keeps_alive_lease_releases_stale_only (test_send_safety.Fix01ConservativeProtectionTests.test_review_close_keeps_alive_lease_releases_stale_only)
核验兜底释放只作用于失联租约：心跳新鲜的残留租约绝不释放。 ... ok
test_heartbeat_thread_beats_and_stops (test_send_safety.HeartbeatFencingTests.test_heartbeat_thread_beats_and_stops)
心跳线程：发送期间持续续租；停止事件/被接管后不再续租。 ... 租约 1 心跳失败（已被接管或释放），停止心跳
ok
test_long_send_alive_heartbeat_not_taken_over (test_send_safety.HeartbeatFencingTests.test_long_send_alive_heartbeat_not_taken_over)
认领已超时但执行者心跳新鲜（长耗时真实发送）：不接管、不释放租约。 ... 任务 1 认领超时，转 needs_review 等待人工核验（不自动重发）
ok
test_node_change_cancels_safely_when_executor_still_alive (test_send_safety.HeartbeatFencingTests.test_node_change_cancels_safely_when_executor_still_alive)
TP-015-FIX01 P0-2（语义修正，替代原 force 强制接管用例）： ... ok
test_node_change_waits_alive_executor_then_completes (test_send_safety.HeartbeatFencingTests.test_node_change_waits_alive_executor_then_completes)
节点修改遇到存活执行者：延长等待其安全完成，不误转核验。 ... 节点修改：在途发送等待超时，0 条失联任务转人工核验
ok
test_old_executor_release_does_not_free_new_lease (test_send_safety.HeartbeatFencingTests.test_old_executor_release_does_not_free_new_lease)
接管后重新授权：旧执行者兜底释放（旧令牌）不得误释新执行者租约。 ... 任务 1 认领超时，转 needs_review 等待人工核验（不自动重发）
ok
test_takeover_rotates_fence_old_executor_blocked (test_send_safety.HeartbeatFencingTests.test_takeover_rotates_fence_old_executor_blocked)
接管轮换隔离令牌：旧执行者续租失败、finalize 失败、不覆盖新状态。 ... 任务 1 认领超时，转 needs_review 等待人工核验（不自动重发）
ok
test_v4_to_v5_migration_zero_loss (test_send_safety.HeartbeatFencingTests.test_v4_to_v5_migration_zero_loss)
v4 旧库升级至当前版本：租约增列、活跃租约回填心跳、历史数据零丢失、重开幂等。 ... ok
test_reopen_idempotent (test_send_safety.MigrationV4Tests.test_reopen_idempotent) ... ok
test_v0_chain_upgrade_zero_loss (test_send_safety.MigrationV4Tests.test_v0_chain_upgrade_zero_loss) ... ok
test_v3_upgrade_zero_loss (test_send_safety.MigrationV4Tests.test_v3_upgrade_zero_loss) ... ok
test_change_node_exception_releases_lock (test_send_safety.NodeChangeConcurrencyTests.test_change_node_exception_releases_lock)
修改事务中注入异常：锁必须释放（不永久阻塞发送），配置回滚不变。 ... ok
test_change_node_keeps_history_logs (test_send_safety.NodeChangeConcurrencyTests.test_change_node_keeps_history_logs) ... ok
test_change_node_timeout_converts_inflight_to_needs_review (test_send_safety.NodeChangeConcurrencyTests.test_change_node_timeout_converts_inflight_to_needs_review)
在途发送等待超时且执行者心跳失联：转 needs_review（不冒险重发），修改随后提交。 ... 在途发送转人工核验：1 条（原因：节点修改等待在途发送超时（wx_node → wx_new），执行者失联，发送结果不确定，转人工核验）
节点修改：在途发送等待超时，1 条失联任务转人工核验
ok
test_change_node_waits_inflight_safe_completion (test_send_safety.NodeChangeConcurrencyTests.test_change_node_waits_inflight_safe_completion)
发送开始后修改节点：修改等待在途安全完成（finalize 释放租约）后才提交。 ... ok
test_concurrent_change_node_only_one_wins (test_send_safety.NodeChangeConcurrencyTests.test_concurrent_change_node_only_one_wins)
两个线程同时修改节点：互斥锁保证只有一个成功，锁最终释放。 ... ok
test_new_send_blocked_while_change_lock_held (test_send_safety.NodeChangeConcurrencyTests.test_new_send_blocked_while_change_lock_held)
修改期间禁止启动新发送（复审 P0-3）：锁存在时授权被拒，已认领任务 ... ok
test_old_node_task_never_sent_under_new_node (test_send_safety.NodeChangeConcurrencyTests.test_old_node_task_never_sent_under_new_node)
旧节点未完成任务清扫为 failed（明确处理结果），新节点下绝不执行旧任务。 ... ok
test_requeued_task_executes_after_real_node_change (test_send_safety.NodeChangeConcurrencyTests.test_requeued_task_executes_after_real_node_change)
真实节点修改流程（复审 P0-3）：修改期间被拒回队的任务，wxid 匹配 ... ok
test_confirm_not_sent_empty_reason_blocked (test_send_safety.ReviewGuiTests.test_confirm_not_sent_empty_reason_blocked) ... ok
test_confirm_not_sent_requeues (test_send_safety.ReviewGuiTests.test_confirm_not_sent_requeues) ... ok
test_confirm_sent_second_confirmation_no_keeps_state (test_send_safety.ReviewGuiTests.test_confirm_sent_second_confirmation_no_keeps_state) ... ok
test_confirm_sent_with_reason_writes_log (test_send_safety.ReviewGuiTests.test_confirm_sent_with_reason_writes_log) ... ok
test_execution_log_dialog_tables (test_send_safety.ReviewGuiTests.test_execution_log_dialog_tables) ... ok
test_main_window_review_entry (test_send_safety.ReviewGuiTests.test_main_window_review_entry) ... ok
test_review_dialog_eight_columns_and_content (test_send_safety.ReviewGuiTests.test_review_dialog_eight_columns_and_content) ... ok
test_concurrent_review_single_winner (test_send_safety.ReviewServiceTests.test_concurrent_review_single_winner)
两个核验操作并发：条件 UPDATE 保证只有一个成功，日志仅一条。 ... ok
test_confirm_not_sent_requeues_then_executes_once (test_send_safety.ReviewServiceTests.test_confirm_not_sent_requeues_then_executes_once) ... ok
test_confirm_sent_records_success_no_resend (test_send_safety.ReviewServiceTests.test_confirm_sent_records_success_no_resend) ... ok
test_list_pending_contains_execution_context (test_send_safety.ReviewServiceTests.test_list_pending_contains_execution_context) ... ok
test_multi_round_review_requeue_attempt_increments (test_send_safety.ReviewServiceTests.test_multi_round_review_requeue_attempt_increments)
多轮核验闭环（复审 P0-1）：确认未发送重新入队后可再次授权执行， ... ok
test_non_needs_review_rejected (test_send_safety.ReviewServiceTests.test_non_needs_review_rejected) ... ok
test_reason_required_both_actions (test_send_safety.ReviewServiceTests.test_reason_required_both_actions) ... ok
test_finalize_failure_releases_abandoned_grant (test_send_safety.SenderExceptionSafetyTests.test_finalize_failure_releases_abandoned_grant)
终态写入失败（凭据已被接管）：兜底释放在途执行记录与租约，不覆盖新状态。 ... ok
test_sender_exception_needs_review_and_lease_released (test_send_safety.SenderExceptionSafetyTests.test_sender_exception_needs_review_and_lease_released) ... 任务 1 发送异常，转人工核验
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\services\scheduler.py", line 179, in run_due
    result = self.sender.send(row["wxid"], row["group_name"], row["message"])
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\tests\test_send_safety.py", line 507, in send
    raise RuntimeError("模拟发送器崩溃（结果不确定）")
RuntimeError: 模拟发送器崩溃（结果不确定）
ok
test_concurrent_import_atomic_dedup_8_threads (test_stability.ConcurrentImportTests.test_concurrent_import_atomic_dedup_8_threads) ... ok
test_create_conflict_returns_none_other_constraints_still_raise (test_stability.ConcurrentImportTests.test_create_conflict_returns_none_other_constraints_still_raise)
ON CONFLICT 只豁免 external_task_id 唯一冲突，其他约束错误不被吞掉。 ... ok
test_sync_service_integrity_error_counted_skipped (test_stability.ConcurrentImportTests.test_sync_service_integrity_error_counted_skipped)
模拟 create 抛 IntegrityError 的兜底路径：计入 skipped，不向外抛异常。 ... ok
test_two_processes_full_scheduler_single_send (test_stability.MultiProcessClaimTests.test_two_processes_full_scheduler_single_send)
两个独立进程各跑一轮完整调度（模拟发送）：只发送一次、日志仅一条。 ... ok
test_two_processes_single_claim_winner (test_stability.MultiProcessClaimTests.test_two_processes_single_claim_winner) ... ok
test_default_no_log_keeps_legacy_behavior (test_stability.RecoveryAtomicityTests.test_default_no_log_keeps_legacy_behavior)
不传 log_detail 的旧调用路径：只改状态不写日志（兼容 0.1.2 行为）。 ... ok
test_log_failure_rolls_back_state_update (test_stability.RecoveryAtomicityTests.test_log_failure_rolls_back_state_update)
日志写入失败 → 状态/重试次数/凭据全部回滚，不出现"状态改了日志缺"。 ... ok
test_scheduler_recovery_under_fault_keeps_sending (test_stability.RecoveryAtomicityTests.test_scheduler_recovery_under_fault_keeps_sending)
调度器整轮恢复遇日志故障：异常传出但任务保持 sending，下轮可重新接管。 ... 任务 1 认领超时，转 needs_review 等待人工核验（不自动重发）
ok
test_max_retries_0 (test_stability.RetrySemanticsTests.test_max_retries_0) ... ok
test_max_retries_1 (test_stability.RetrySemanticsTests.test_max_retries_1) ... ok
test_max_retries_3 (test_stability.RetrySemanticsTests.test_max_retries_3) ... ok
test_success_on_last_allowed_retry (test_stability.RetrySemanticsTests.test_success_on_last_allowed_retry)
max_retries=3 时第 4 次执行（最后一次重试机会）成功仍被接受。 ... ok
test_delete_sending_rejected (test_stability.SendingProtectionTests.test_delete_sending_rejected) ... ok
test_finalize_then_edit_allowed (test_stability.SendingProtectionTests.test_finalize_then_edit_allowed)
执行完成（终态）后恢复可编辑可删除。 ... ok
test_non_sending_update_delete_still_work (test_stability.SendingProtectionTests.test_non_sending_update_delete_still_work) ... ok
test_service_raises_clear_chinese_error (test_stability.SendingProtectionTests.test_service_raises_clear_chinese_error) ... ok
test_update_sending_rejected (test_stability.SendingProtectionTests.test_update_sending_rejected) ... ok
test_key_masked_and_not_in_logs (test_ui_framework.ApiKeySafetyTests.test_key_masked_and_not_in_logs)
保存后 Key 掩码展示；明文不出现在普通日志与同步日志表（§5.4/§9）。 ... ok
test_key_visibility_toggle (test_ui_framework.ApiKeySafetyTests.test_key_visibility_toggle) ... ok
test_no_fake_connection_success (test_ui_framework.ApiKeySafetyTests.test_no_fake_connection_success)
不存在虚假连接成功状态（§9）：测试连接永远明示未配置真实接口。 ... ok
test_sync_page_marks_mock (test_ui_framework.ApiKeySafetyTests.test_sync_page_marks_mock) ... ok
test_cards_follow_database_stats (test_ui_framework.DashboardRealDataTests.test_cards_follow_database_stats)
首页卡片来自 SQLite 真实统计，随数据变化（§4/§9，禁止固定假数据）。 ... ok
test_recent_tasks_and_detail_signal (test_ui_framework.DashboardRealDataTests.test_recent_tasks_and_detail_signal) ... ok
test_run_status_shows_real_node_and_mock_sync (test_ui_framework.DashboardRealDataTests.test_run_status_shows_real_node_and_mock_sync) ... ok
test_unmapped_not_equated (test_ui_framework.GroupConfigTests.test_unmapped_not_equated) ... ok
test_updated_at_recorded_and_shown (test_ui_framework.GroupConfigTests.test_updated_at_recorded_and_shown) ... ok
test_history_search_and_result_filter (test_ui_framework.HistoryAndScheduleTests.test_history_search_and_result_filter) ... ok
test_schedule_page_readonly_plan (test_ui_framework.HistoryAndScheduleTests.test_schedule_page_readonly_plan) ... ok
test_all_ten_pages_switchable (test_ui_framework.NavigationTests.test_all_ten_pages_switchable) ... ok
test_default_page_is_dashboard (test_ui_framework.NavigationTests.test_default_page_is_dashboard) ... ok
test_sidebar_click_switches_page (test_ui_framework.NavigationTests.test_sidebar_click_switches_page) ... ok
test_sidebar_structure_matches_spec (test_ui_framework.NavigationTests.test_sidebar_structure_matches_spec)
导航固定结构：工作台｜任务中心3页｜数据中心3页｜系统管理3页（§3）。 ... ok
test_status_labels_namespace_compatible (test_ui_framework.NavigationTests.test_status_labels_namespace_compatible)
STATUS_LABELS 唯一定义处迁移后，main_window 命名空间保持同一对象。 ... ok
test_confirm_not_sent_surfaces_safety_rejection (test_ui_framework.ReviewSafetyUiTests.test_confirm_not_sent_surfaces_safety_rejection)
执行者存活守卫拒绝时，界面明确提示且不改变任务状态（不绕过发送保护）。 ... ok
test_review_page_lists_pending (test_ui_framework.ReviewSafetyUiTests.test_review_page_lists_pending) ... ok
test_empty_state_toggle (test_ui_framework.TaskPageFilterTests.test_empty_state_toggle) ... ok
test_time_range_filter (test_ui_framework.TaskPageFilterTests.test_time_range_filter) ... ok
test_page_switch_no_new_threads_or_connections (test_ui_framework.ThreadAndConnectionTests.test_page_switch_no_new_threads_or_connections)
页面切换不重复启动后台线程、不重复创建数据库连接（§7/§9）。 ... ok
test_pages_share_same_repo (test_ui_framework.ThreadAndConnectionTests.test_pages_share_same_repo) ... ok
test_close_action_ask_cancel_keeps_window (test_ui_framework.WindowBehaviorTests.test_close_action_ask_cancel_keeps_window) ... ok
test_close_action_tray_hides_and_keeps_threads (test_ui_framework.WindowBehaviorTests.test_close_action_tray_hides_and_keeps_threads) ... ok
test_default_close_action_is_exit (test_ui_framework.WindowBehaviorTests.test_default_close_action_is_exit) ... ok
test_default_size_and_title (test_ui_framework.WindowBehaviorTests.test_default_size_and_title) ... ok
test_license_page_marks_dev_state (test_ui_framework.WindowBehaviorTests.test_license_page_marks_dev_state) ... ok
test_maximize_and_restore (test_ui_framework.WindowBehaviorTests.test_maximize_and_restore) ... ok
test_minimize_button_fallback_when_tray_unavailable (test_ui_framework.WindowBehaviorTests.test_minimize_button_fallback_when_tray_unavailable) ... ok
test_ui_settings_persist_and_reload (test_ui_framework.WindowBehaviorTests.test_ui_settings_persist_and_reload) ... ok
test_clear_config (test_ui_integration_tp002.ApiConfigPersist.test_clear_config) ... ok
test_key_not_in_log_file (test_ui_integration_tp002.ApiConfigPersist.test_key_not_in_log_file) ... ok
test_save_persist_reopen_and_mask (test_ui_integration_tp002.ApiConfigPersist.test_save_persist_reopen_and_mask) ... ok
test_all_cards_match_sqlite_stats (test_ui_integration_tp002.DashboardStatsConsistency.test_all_cards_match_sqlite_stats) ... ok
test_cards_refresh_after_status_change (test_ui_integration_tp002.DashboardStatsConsistency.test_cards_refresh_after_status_change) ... ok
test_empty_state_shows_zero_and_empty_hint (test_ui_integration_tp002.DashboardStatsConsistency.test_empty_state_shows_zero_and_empty_hint) ... ok
test_dashboard_refresh_error_no_crash (test_ui_integration_tp002.ErrorHandling.test_dashboard_refresh_error_no_crash) ... 工作台数据加载失败：db down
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
test_group_refresh_error_no_crash (test_ui_integration_tp002.ErrorHandling.test_group_refresh_error_no_crash) ... 群配置加载失败：db down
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
test_history_refresh_error_no_crash (test_ui_integration_tp002.ErrorHandling.test_history_refresh_error_no_crash) ... 发送记录加载失败：db down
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
test_main_refresh_error_no_crash (test_ui_integration_tp002.ErrorHandling.test_main_refresh_error_no_crash) ... 任务列表加载失败：db down
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\main_window.py", line 790, in refresh
    self._refresh_impl()
    ~~~~~~~~~~~~~~~~~~^^
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\main_window.py", line 794, in _refresh_impl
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
test_node_refresh_error_no_crash (test_ui_integration_tp002.ErrorHandling.test_node_refresh_error_no_crash) ... 节点信息加载失败：db down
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
test_review_refresh_error_no_crash (test_ui_integration_tp002.ErrorHandling.test_review_refresh_error_no_crash) ... 待核验列表加载失败：db down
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
test_sync_refresh_error_no_crash (test_ui_integration_tp002.ErrorHandling.test_sync_refresh_error_no_crash) ... 同步配置加载失败：db down
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\sync_page.py", line 136, in refresh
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
test_add_update_delete_mapping_and_operation_log (test_ui_integration_tp002.GroupCrud.test_add_update_delete_mapping_and_operation_log) ... ok
test_duplicate_add_rejected (test_ui_integration_tp002.GroupCrud.test_duplicate_add_rejected) ... 新增映射失败：外部群名已存在映射：外部群B（请使用修改而非新增）
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\ui\pages\group_page.py", line 197, in add_mapping
    self.win.task_group.add_mapping(self.mapping_external.text(), self.mapping_actual.text())
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\services\task_group_service.py", line 118, in add_mapping
    raise ValueError(f"外部群名已存在映射：{external}（请使用修改而非新增）")
ValueError: 外部群名已存在映射：外部群B（请使用修改而非新增）
ok
test_enable_disable_and_resolve_safety (test_ui_integration_tp002.GroupCrud.test_enable_disable_and_resolve_safety) ... ok
test_operation_log_persist_reopen (test_ui_integration_tp002.GroupCrud.test_operation_log_persist_reopen) ... ok
test_v5_to_v6_history_visible_in_ui (test_ui_integration_tp002.LegacyUpgradeUi.test_v5_to_v6_history_visible_in_ui) ... ok
test_duplicate_sync_skipped_restores_button (test_ui_integration_tp002.MockSyncGuiResponsive.test_duplicate_sync_skipped_restores_button) ... ok
test_manual_sync_gui_alive_and_task_visible (test_ui_integration_tp002.MockSyncGuiResponsive.test_manual_sync_gui_alive_and_task_visible) ... ok
test_sync_network_error_no_crash (test_ui_integration_tp002.MockSyncGuiResponsive.test_sync_network_error_no_crash) ... 同步失败：kind=network reason=模拟网络异常（测试用，非真实请求）
ok
test_change_node_sweeps_mismatch_and_validates (test_ui_integration_tp002.NodeRuleIntact.test_change_node_sweeps_mismatch_and_validates) ... ok
test_unconfigured_node_rejects_all (test_ui_integration_tp002.NodeRuleIntact.test_unconfigured_node_rejects_all) ... ok
test_validate_rejects_empty_null_space_mismatch (test_ui_integration_tp002.NodeRuleIntact.test_validate_rejects_empty_null_space_mismatch) ... ok
test_confirm_not_sent_no_lease_requeues (test_ui_integration_tp002.ReviewRealService.test_confirm_not_sent_no_lease_requeues) ... ok
test_confirm_sent_no_lease_terminal (test_ui_integration_tp002.ReviewRealService.test_confirm_sent_no_lease_terminal) ... ok
test_live_lease_rejects_then_recovers_after_release (test_ui_integration_tp002.ReviewRealService.test_live_lease_rejects_then_recovers_after_release) ... ok
test_reason_required_by_service (test_ui_integration_tp002.ReviewRealService.test_reason_required_by_service) ... ok
test_search_by_task_id_external_group_and_filter (test_ui_integration_tp002.SendLogQuery.test_search_by_task_id_external_group_and_filter) ... ok
test_simulated_label_and_task_detail_entry (test_ui_integration_tp002.SendLogQuery.test_simulated_label_and_task_detail_entry) ... ok
test_detail_dialog_includes_created_at (test_ui_integration_tp002.TaskListSearchFilterDetail.test_detail_dialog_includes_created_at) ... ok
test_paused_stopped_needs_review_display (test_ui_integration_tp002.TaskListSearchFilterDetail.test_paused_stopped_needs_review_display) ... ok
test_search_by_external_id_and_title (test_ui_integration_tp002.TaskListSearchFilterDetail.test_search_by_external_id_and_title) ... ok
test_status_filter (test_ui_integration_tp002.TaskListSearchFilterDetail.test_status_filter) ... ok

----------------------------------------------------------------------
Ran 394 tests in 148.538s

OK

```
