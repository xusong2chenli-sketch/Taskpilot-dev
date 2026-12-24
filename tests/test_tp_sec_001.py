"""TP-SEC-001 安全加固 — 功能测试。

覆盖任务书 §阶段5「必须验证」中本轮增量项（历史已覆盖项见
test_real_api_tp001r1/r2 与 test_send_safety）：
- 日志安全：输出端强制脱敏（凭据键值/裸手机号打码）、脱敏异常 fail closed
  丢弃、异常堆栈脱敏；
- 授权失效门控：开关默认关闭行为零变化；开启后未激活/过期/异密钥一律拦截；
  合法激活放行；授权服务异常 fail closed；解除后恢复；
- 密钥轮换：换校验密钥后旧令牌 signature_invalid → 门控拦截；
- 安全审计：明文 API Key 识别、加密存储不误报、配置损坏识别（不含原文）、
  授权状态敏感提示、日志目录检查、本地接口静态守卫；
- 设置服务：enforce_license 开关系列行为。
"""
import json
import logging
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from taskpilot.database import Database
from taskpilot.models import Task
from taskpilot.repository import TaskRepository
from taskpilot.services.account_service import AccountRepository, AccountService
from taskpilot.services.device_id import device_fingerprint
from taskpilot.services.license_service import (LICENSE_STATE_KEY, LicenseService,
                                                REASON_EXPIRED, REASON_BAD_SIGN,
                                                mock_issue_activation_code)
from taskpilot.services.node_service import NodeService
from taskpilot.services.scheduler import TaskScheduler
from taskpilot.services.security_audit import (audit_summary, LEVEL_WARN,
                                               run_audit)
from taskpilot.services.settings_service import SettingsService
from taskpilot import logutil

NOW = datetime(2026, 12, 23, 10, 0, 0)
PAST = "2020-01-01T00:00:00"
NODE_WXID = "wx_sec"
SECRET_A = "unit-test-secret-A-0123456789"
SECRET_B = "unit-test-secret-B-0123456789"


# ================= 日志安全 =================

class LogRedactionTests(unittest.TestCase):
    def _make_record(self, msg, *args, exc=None):
        record = logging.LogRecord("t", logging.INFO, "f.py", 1, msg, args or None, None)
        if exc is not None:
            try:
                raise exc
            except Exception:
                import sys
                record.exc_info = sys.exc_info()
        return record

    def test_credential_kv_masked(self):
        f = logutil.RedactingFilter()
        rec = self._make_record("保存失败 api_key=%s Authorization: 'Bearer abc123'", "SUPERSECRET123")
        self.assertTrue(f.filter(rec))
        out = rec.getMessage()
        self.assertNotIn("SUPERSECRET123", out)
        self.assertNotIn("abc123", out)
        self.assertIn("[已脱敏]", out)

    def test_bare_phone_email_masked(self):
        f = logutil.RedactingFilter()
        rec = self._make_record("联系人手机13812345678 邮箱someone@corp.cn")
        self.assertTrue(f.filter(rec))
        out = rec.getMessage()
        self.assertNotIn("13812345678", out)
        self.assertNotIn("someone@corp.cn", out)

    def test_normal_message_untouched(self):
        f = logutil.RedactingFilter()
        rec = self._make_record("任务 %s 执行成功", 42)
        self.assertTrue(f.filter(rec))
        self.assertEqual(rec.getMessage(), "任务 42 执行成功")

    def test_filter_fail_closed_on_error(self):
        f = logutil.RedactingFilter()
        rec = self._make_record("任意消息")
        with mock.patch.object(logutil, "sanitize_text", side_effect=RuntimeError("boom")):
            self.assertFalse(f.filter(rec))  # 脱敏异常 → 丢弃该条，不漏原文

    def test_exception_stack_masked(self):
        fmt = logutil.SecureFormatter(logutil.LOG_FORMAT)
        rec = self._make_record("请求失败", exc=ValueError("响应含 token=LEAKED-TOKEN-999"))
        text = fmt.format(rec)
        self.assertNotIn("LEAKED-TOKEN-999", text)
        self.assertIn("ValueError", text)  # 异常类别保留可诊断

    def test_setup_logging_installs_filter_and_rotating(self):
        with tempfile.TemporaryDirectory() as td:
            root = logging.getLogger()
            old = list(root.handlers)
            added = []
            try:
                with mock.patch.object(logutil, "DATA_DIR", Path(td)):
                    logutil.setup_logging()
                    logutil.setup_logging()  # 幂等：不叠加
                added = [x for x in root.handlers if x not in old]
                self.assertEqual(len(added), 1)
                h = added[0]
                self.assertIsInstance(h, logging.handlers.RotatingFileHandler)
                self.assertTrue(any(isinstance(fl, logutil.RedactingFilter)
                                    for fl in h.filters))
            finally:
                for x in added:
                    root.removeHandler(x)
                    try:
                        x.close()
                    except Exception:
                        pass


# ================= 授权门控 =================

class GateBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db")
        self.repo = TaskRepository(self.db)
        self.settings = SettingsService(self.repo)
        self.accounts = AccountService(AccountRepository(self.db))
        self.node = NodeService(self.db, accounts=self.accounts)
        self.node.configure(NODE_WXID)
        self.sched = TaskScheduler(self.repo, account_service=self.accounts,
                                   settings=self.settings, node_service=self.node)
        self.env = mock.patch.dict(os.environ, {}, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def make_task(self):
        return self.repo.create(Task(wxid=NODE_WXID, group_name="群", message="内容",
                                     scheduled_at=PAST))

    def activate(self, secret, valid_days=30):
        code = mock_issue_activation_code(secret, device_fingerprint(),
                                          valid_days=valid_days,
                                          revalidate_after_days=None,
                                          issued_at=NOW.strftime("%Y-%m-%dT%H:%M:%S"))
        os.environ["TASKPILOT_LICENSE_SECRET"] = secret
        st = LicenseService(self.repo).activate(code)
        self.assertTrue(st.get("licensed"), st.get("message"))
        return code


class LicenseGateTests(GateBase):
    def test_default_off_behavior_unchanged(self):
        tid = self.make_task()
        outcomes = self.sched.run_due(NOW)
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(self.repo.get(tid)["status"], "simulated")

    def test_on_not_activated_blocks(self):
        self.settings.set_enforce_license(True)
        tid = self.make_task()
        outcomes = self.sched.run_due(NOW)
        self.assertEqual(outcomes, [])
        self.assertEqual(self.repo.get(tid)["status"], "pending")  # 保持原状态
        self.assertIn("授权", self.sched.last_error or "")

    def test_on_licensed_passes(self):
        self.activate(SECRET_A)
        self.settings.set_enforce_license(True)
        tid = self.make_task()
        outcomes = self.sched.run_due(NOW)
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(self.repo.get(tid)["status"], "simulated")

    def test_key_rotation_blocks(self):
        self.activate(SECRET_A)
        self.settings.set_enforce_license(True)
        tid = self.make_task()
        # 密钥轮换：服务端换密钥后旧激活码视为签名无效 → fail closed 拦截
        os.environ["TASKPILOT_LICENSE_SECRET"] = SECRET_B
        outcomes = self.sched.run_due(NOW)
        self.assertEqual(outcomes, [])
        st = LicenseService(self.repo).status(persist=False)
        self.assertEqual(st["reason"], REASON_BAD_SIGN)
        self.assertEqual(self.repo.get(tid)["status"], "pending")

    def test_expired_token_blocks(self):
        self.activate(SECRET_A)
        self.settings.set_enforce_license(True)
        tid = self.make_task()
        # 用时间注入签发一个已过期的令牌覆盖本机状态（模拟到期日过后）
        past = NOW - timedelta(days=40)
        code = mock_issue_activation_code(SECRET_A, device_fingerprint(),
                                          valid_days=5, revalidate_after_days=None,
                                          issued_at=past.strftime("%Y-%m-%dT%H:%M:%S"))
        self.repo.set_setting(LICENSE_STATE_KEY, json.dumps(
            {"token": code, "validated_at": past.strftime("%Y-%m-%dT%H:%M:%S"),
             "watermark": past.strftime("%Y-%m-%dT%H:%M:%S"),
             "activated_at": past.strftime("%Y-%m-%dT%H:%M:%S")}))
        with mock.patch("taskpilot.time_utils.business_now",
                        return_value=NOW.replace(tzinfo=None)):
            st = LicenseService(self.repo).status(persist=False)
            self.assertEqual(st["reason"], REASON_EXPIRED)
            outcomes = self.sched.run_due(NOW)
        self.assertEqual(outcomes, [])
        self.assertEqual(self.repo.get(tid)["status"], "pending")

    def test_deactivate_then_blocks(self):
        self.activate(SECRET_A)
        self.settings.set_enforce_license(True)
        self.make_task()
        self.assertEqual(len(self.sched.run_due(NOW)), 1)
        LicenseService(self.repo).deactivate()
        tid2 = self.make_task()
        self.assertEqual(self.sched.run_due(NOW + timedelta(minutes=1)), [])
        self.assertEqual(self.repo.get(tid2)["status"], "pending")

    def test_service_exception_fail_closed(self):
        self.settings.set_enforce_license(True)
        tid = self.make_task()
        with mock.patch.object(self.sched.license, "status",
                               side_effect=RuntimeError("内部异常 secret=LEAK")):
            outcomes = self.sched.run_due(NOW)
        self.assertEqual(outcomes, [])
        self.assertEqual(self.repo.get(tid)["status"], "pending")
        self.assertNotIn("LEAK", self.sched.last_error or "")  # 异常原文不外泄


# ================= 设置开关 =================

class EnforceSettingTests(GateBase):
    def test_roundtrip_and_default(self):
        self.assertFalse(self.settings.get_enforce_license())
        self.assertTrue(self.settings.set_enforce_license(True))
        self.assertTrue(self.settings.get_enforce_license())
        self.assertFalse(self.settings.set_enforce_license(False))
        self.assertFalse(self.settings.get_enforce_license())

    def test_garbage_value_is_off(self):
        self.repo.set_setting(SettingsService.ENFORCE_LICENSE_KEY, "??")
        self.assertFalse(self.settings.get_enforce_license())


# ================= 安全审计 =================

class AuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db")
        self.repo = TaskRepository(self.db)
        self.dataenv = mock.patch.dict(os.environ, {}, clear=True)
        self.dataenv.start()

    def tearDown(self):
        self.dataenv.stop()
        self.tmp.cleanup()

    def _codes(self, findings):
        return [f["code"] for f in findings]

    def test_plaintext_api_key_flagged(self):
        self.repo.set_setting("api_config", json.dumps(
            {"base_url": "https://x", "api_key": "PLAIN-KEY-VALUE", "key_encrypted": False}))
        findings = run_audit(self.db)
        self.assertIn("plaintext_api_key", self._codes(findings))
        text = json.dumps(findings, ensure_ascii=False)
        self.assertNotIn("PLAIN-KEY-VALUE", text)  # 审计输出不含密钥原文

    def test_encrypted_key_not_flagged(self):
        self.repo.set_setting("api_config", json.dumps(
            {"base_url": "https://x", "api_key": "BASE64CIPHER==", "key_encrypted": True}))
        findings = [f for f in run_audit(self.db) if f["code"] == "plaintext_api_key"
                    and "api_config " in f["detail"]]
        self.assertEqual(findings, [])

    def test_corrupt_config_reported_without_raw(self):
        self.repo.set_setting("api_config", "{损坏的JSON!!")
        findings = run_audit(self.db)
        self.assertIn("config_corrupt", self._codes(findings))
        self.assertNotIn("损坏的JSON!!", json.dumps(findings, ensure_ascii=False))

    def test_license_state_info(self):
        self.repo.set_setting(LICENSE_STATE_KEY, '{"token": "TP1-x.y"}')
        codes = self._codes(run_audit(self.db))
        self.assertIn("sensitive_state_present", codes)
        self.assertNotIn("license_state_corrupt", codes)

    def test_license_state_corrupt(self):
        self.repo.set_setting(LICENSE_STATE_KEY, "not-json")
        self.assertIn("license_state_corrupt", self._codes(run_audit(self.db)))

    def test_no_local_listener_in_shipped_code(self):
        findings = [f for f in run_audit(self.db) if f["code"] == "local_listener_risk"]
        self.assertEqual(findings, [], "正式源码不应含本地网络监听")

    def test_log_dir_checks(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch("taskpilot.services.security_audit.DATA_DIR", Path(td)):
                findings = run_audit(self.db)
        self.assertNotIn("log_dir_unwritable", self._codes(findings))

    def test_log_dir_unwritable_detected(self):
        with tempfile.TemporaryDirectory() as td:
            blocker = Path(td) / "blocker.txt"
            blocker.write_text("x")
            with mock.patch("taskpilot.services.security_audit.DATA_DIR", blocker):
                findings = run_audit(self.db)
        self.assertIn("log_dir_unwritable", self._codes(findings))

    def test_summary_shape(self):
        summary = audit_summary(self.db)
        self.assertIn("findings", summary)
        self.assertEqual(summary["warn"],
                         sum(1 for f in summary["findings"] if f["level"] == LEVEL_WARN))
        self.assertIsInstance(summary["clean"], bool)

    def test_db_read_failure_reported(self):
        class BrokenDb:
            def connect(self):
                raise sqlite3.DatabaseError("file is not a database")
        codes = self._codes(run_audit(BrokenDb()))
        self.assertIn("db_read_failed", codes)


if __name__ == "__main__":
    unittest.main()
