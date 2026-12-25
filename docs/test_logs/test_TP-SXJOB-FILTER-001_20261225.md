# TaskPilot TP-SXJOB-FILTER-001 测试日志
# 日期: 2026-12-25 23:36:38  分支: feature/TP-UI-STD-002-ui004-redesign  HEAD: 732d8cee452fab1439239f2cb62bb9f7c52105ca
# Python: Python 3.14.6

===== L1 专项: test_tp_sxjob_filter_001 (UI用例含 QT_TEST_UI=1) =====
test_build_server_params_keyword_gating (tests.test_tp_sxjob_filter_001.TestConfigHelpers.test_build_server_params_keyword_gating) ... ok
test_build_server_params_whitelist (tests.test_tp_sxjob_filter_001.TestConfigHelpers.test_build_server_params_whitelist) ... ok
test_config_hash (tests.test_tp_sxjob_filter_001.TestConfigHelpers.test_config_hash) ... ok
test_defaults (tests.test_tp_sxjob_filter_001.TestConfigHelpers.test_defaults) ... ok
test_keep_keys_new_fields (tests.test_tp_sxjob_filter_001.TestConfigHelpers.test_keep_keys_new_fields) ... ok
test_normalize_ignores_unknown_keys (tests.test_tp_sxjob_filter_001.TestConfigHelpers.test_normalize_ignores_unknown_keys) ... ok
test_split_keywords (tests.test_tp_sxjob_filter_001.TestConfigHelpers.test_split_keywords) ... ok
test_validate_errors (tests.test_tp_sxjob_filter_001.TestConfigHelpers.test_validate_errors) ... ok
test_cancel_midway (tests.test_tp_sxjob_filter_001.TestEdgePaths.test_cancel_midway) ... ok
test_max_pages_protection (tests.test_tp_sxjob_filter_001.TestEdgePaths.test_max_pages_protection) ... ok
test_mid_page_failure_not_disguised (tests.test_tp_sxjob_filter_001.TestEdgePaths.test_mid_page_failure_not_disguised) ... ok
test_module_isolation_evidence (tests.test_tp_sxjob_filter_001.TestEdgePaths.test_module_isolation_evidence)
零副作用静态证据：服务模块 import 层面无任何入库/发送/引擎引用。 ... ok
test_offset_echo_mismatch (tests.test_tp_sxjob_filter_001.TestEdgePaths.test_offset_echo_mismatch) ... ok
test_progress_callback (tests.test_tp_sxjob_filter_001.TestEdgePaths.test_progress_callback) ... ok
test_initial_empty_state (tests.test_tp_sxjob_filter_001.TestJobFilterDialogUI.test_initial_empty_state) ... ok
test_no_key_leak_in_widgets (tests.test_tp_sxjob_filter_001.TestJobFilterDialogUI.test_no_key_leak_in_widgets) ... ok
test_render_error_and_canceled_states (tests.test_tp_sxjob_filter_001.TestJobFilterDialogUI.test_render_error_and_canceled_states) ... ok
test_render_success_and_missing_url (tests.test_tp_sxjob_filter_001.TestJobFilterDialogUI.test_render_success_and_missing_url) ... ok
test_save_config_writes_json_and_warns_not_import (tests.test_tp_sxjob_filter_001.TestJobFilterDialogUI.test_save_config_writes_json_and_warns_not_import) ... ok
test_save_invalid_config_blocked (tests.test_tp_sxjob_filter_001.TestJobFilterDialogUI.test_save_invalid_config_blocked) ... ok
test_start_pull_requires_stored_key (tests.test_tp_sxjob_filter_001.TestJobFilterDialogUI.test_start_pull_requires_stored_key) ... ok
test_start_pull_uses_single_flight_channel (tests.test_tp_sxjob_filter_001.TestJobFilterDialogUI.test_start_pull_uses_single_flight_channel) ... ok
test_default_signature_unchanged (tests.test_tp_sxjob_filter_001.TestJobListWhitelistPassthrough.test_default_signature_unchanged) ... ok
test_filters_whitelist_and_ignore (tests.test_tp_sxjob_filter_001.TestJobListWhitelistPassthrough.test_filters_whitelist_and_ignore) ... sxjob job_list 忽略非白名单查询参数：evil_param
sxjob job_list 忽略非白名单查询参数：empty
ok
test_auth_error_no_degrade (tests.test_tp_sxjob_filter_001.TestTestPullRealStub.test_auth_error_no_degrade) ... C:\Users\小狮子\AppData\Local\Qianwen\User Data\qwen-agent\resources\runtimes\python\3.14.6\Lib\tempfile.py:484: ResourceWarning: Implicitly cleaning up <HTTPError 422: 'Unprocessable Content'>
  _warnings.warn(self.warn_message, ResourceWarning)
ok
test_basic_pagination_success (tests.test_tp_sxjob_filter_001.TestTestPullRealStub.test_basic_pagination_success) ... ok
test_blacklist (tests.test_tp_sxjob_filter_001.TestTestPullRealStub.test_blacklist) ... ok
test_first_page_structure_error (tests.test_tp_sxjob_filter_001.TestTestPullRealStub.test_first_page_structure_error) ... ok
test_local_filters_salary_welfare_views_keyword (tests.test_tp_sxjob_filter_001.TestTestPullRealStub.test_local_filters_salary_welfare_views_keyword) ... ok
test_max_count_truncation (tests.test_tp_sxjob_filter_001.TestTestPullRealStub.test_max_count_truncation) ... ok
test_missing_salary_excluded (tests.test_tp_sxjob_filter_001.TestTestPullRealStub.test_missing_salary_excluded) ... ok
test_no_dedup_keeps_all (tests.test_tp_sxjob_filter_001.TestTestPullRealStub.test_no_dedup_keeps_all) ... ok
test_server_param_degrade_to_local (tests.test_tp_sxjob_filter_001.TestTestPullRealStub.test_server_param_degrade_to_local) ... sxjob 服务端筛选参数拉取失败（平台业务错误（code=40001）：非法参数（桩）），回落纯分页＋本地筛选
ok
test_zero_side_effects (tests.test_tp_sxjob_filter_001.TestTestPullRealStub.test_zero_side_effects) ... ok

----------------------------------------------------------------------
Ran 34 tests in 17.347s

OK

===== L1 专项: test_tp_realsend_001 =====
test_clipboard_failure_before_submit_retryable (tests.test_tp_realsend_001.AutoSenderTests.test_clipboard_failure_before_submit_retryable) ... ok
test_empty_content_rejected_without_touching_driver (tests.test_tp_realsend_001.AutoSenderTests.test_empty_content_rejected_without_touching_driver) ... ok
test_final_enter_exception_raises_for_needs_review (tests.test_tp_realsend_001.AutoSenderTests.test_final_enter_exception_raises_for_needs_review) ... ok
test_foreground_check_failure_aborts_before_send (tests.test_tp_realsend_001.AutoSenderTests.test_foreground_check_failure_aborts_before_send) ... ok
test_normal_flow_key_sequence_clipboard_and_audit (tests.test_tp_realsend_001.AutoSenderTests.test_normal_flow_key_sequence_clipboard_and_audit) ... ok
test_pre_submit_exception_is_retryable_not_sent (tests.test_tp_realsend_001.AutoSenderTests.test_pre_submit_exception_is_retryable_not_sent) ... ok
test_window_not_found_aborts_retryable (tests.test_tp_realsend_001.AutoSenderTests.test_window_not_found_aborts_retryable) ... ok
test_off_routes_to_mock (tests.test_tp_realsend_001.RoutingSenderTests.test_off_routes_to_mock) ... ok
test_on_mapped_uses_actual_group (tests.test_tp_realsend_001.RoutingSenderTests.test_on_mapped_uses_actual_group) ... ok
test_on_unmapped_rejected (tests.test_tp_realsend_001.RoutingSenderTests.test_on_unmapped_rejected) ... ok
test_on_without_resolver_uses_raw_group (tests.test_tp_realsend_001.RoutingSenderTests.test_on_without_resolver_uses_raw_group) ... ok
test_real_exception_propagates (tests.test_tp_realsend_001.RoutingSenderTests.test_real_exception_propagates) ... ok
test_mock_success_stays_simulated (tests.test_tp_realsend_001.SchedulerTerminalTests.test_mock_success_stays_simulated) ... ok
test_real_exception_needs_review_not_resent (tests.test_tp_realsend_001.SchedulerTerminalTests.test_real_exception_needs_review_not_resent) ... 任务 1 发送异常，转人工核验
Traceback (most recent call last):
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\taskpilot\services\scheduler.py", line 272, in run_due
    result = self.sender.send(row["wxid"], row["group_name"], row["message"])
  File "D:\TaskPilot\TaskPilot_开发测试版_0.1.4\tests\test_tp_realsend_001.py", line 263, in send
    raise self.exc
RuntimeError: 真实发送结果不确定（可能已发出）
ok
test_real_success_finalizes_completed (tests.test_tp_realsend_001.SchedulerTerminalTests.test_real_success_finalizes_completed) ... ok
test_default_off_and_persistence (tests.test_tp_realsend_001.SettingsToggleTests.test_default_off_and_persistence) ... 真实发送开关已开启（开启后消息将真实出现在企业微信群中）
真实发送开关已关闭（开启后消息将真实出现在企业微信群中）
ok

----------------------------------------------------------------------
Ran 16 tests in 2.732s

OK

===== L2 直接影响回归: send_safety + node_rule + reliability =====
.....最大重试次数非法（'abc'），回退默认 3
........
----------------------------------------------------------------------
Ran 135 tests in 36.432s

OK

===== L2 回归: int001 + ui_framework + workbench + filter =====
    self.assertIn("未接入", states["license"]["note"])
    ~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: '未接入' not found in '占位模式（校验密钥未配置，不校验授权）'

----------------------------------------------------------------------
Ran 105 tests in 59.532s

FAILED (failures=1, skipped=8)
