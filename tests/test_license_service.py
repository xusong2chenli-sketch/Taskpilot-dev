"""TP-LIC-001 软件授权功能测试。

覆盖任务书 §57-60 验收点：合法激活、篡改令牌拒绝、设备指纹不匹配拒绝、
有效期过期、断网 7 天离线宽限、超宽限挂起、防时间回拨、无效激活码格式、
占位模式（未配置密钥不校验不谎报）。

签发使用 mock_issue_activation_code（模拟签发器，src 恒为 mock），
密钥通过环境变量 TASKPILOT_LICENSE_SECRET 注入测试进程。
"""
import os
import unittest
from datetime import datetime, timedelta
from unittest import mock

from taskpilot import time_utils
from taskpilot.services import device_id
from taskpilot.services import license_service as ls


class MockRepo:
    """仅实现 LicenseService 用到的 setting 读写。"""

    def __init__(self):
        self._settings = {}

    def get_setting(self, key):
        return self._settings.get(key)

    def set_setting(self, key, value):
        self._settings[key] = value


def _shift_days(days: int) -> str:
    return (time_utils.business_now() + timedelta(days=days)).strftime(time_utils.STORAGE_FORMAT)


class TestLicenseService(unittest.TestCase):
    SECRET = "unit-test-secret-not-a-real-key"

    def setUp(self):
        self.repo = MockRepo()
        self.svc = ls.LicenseService(self.repo)
        self.fp = device_id.device_fingerprint()
        self._env = mock.patch.dict(os.environ, {ls.ENV_SECRET: self.SECRET})
        self._env.start()
        self.addCleanup(self._env.stop)

    def _issue(self, **kw):
        return ls.mock_issue_activation_code(self.SECRET, self.fp, **kw)

    # ---------- 占位模式 ----------

    def test_placeholder_mode_without_secret(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            os.environ.pop(ls.ENV_SECRET, None)
            os.environ.pop(ls.ENV_SECRET_FILE, None)
            st = self.svc.status()
            self.assertEqual(st["mode"], "placeholder")
            self.assertFalse(st["licensed"])
            with self.assertRaises(ls.LicenseError):
                self.svc.activate("anything")

    def test_not_activated_initially(self):
        st = self.svc.status()
        self.assertEqual(st["mode"], "mock-issuance")
        self.assertFalse(st["licensed"])
        self.assertEqual(st["reason"], ls.REASON_NOT_ACTIVATED)

    # ---------- 激活与校验 ----------

    def test_activate_valid_code(self):
        st = self.svc.activate(self._issue(valid_days=30, revalidate_after_days=20))
        self.assertTrue(st["licensed"])
        self.assertEqual(st["reason"], ls.REASON_OK)
        self.assertEqual(st["mode"], "mock-issuance")
        self.assertTrue(st["device_bound"])
        self.assertEqual(st["payload"]["src"], "mock")  # 必须如实标记模拟签发
        # 状态持久化到 repo
        self.assertIn(ls.LICENSE_STATE_KEY, self.repo._settings)
        self.assertTrue(self.repo._settings[ls.LICENSE_STATE_KEY])

    def test_activate_long_term_no_exp(self):
        st = self.svc.activate(self._issue())
        self.assertTrue(st["licensed"])
        self.assertIsNone(st["expires_at"])
        self.assertIsNone(st["revalidate_by"])

    def test_tampered_token_rejected(self):
        code = self._issue(valid_days=30)
        payload_b64, _, sig = code[4:].partition(".")
        tampered = "TP1-" + payload_b64[:-2] + ("QQ" if not payload_b64.endswith("QQ") else "AA") + "." + sig
        st = self.svc.activate(tampered)
        self.assertFalse(st["licensed"])
        self.assertIn(st["reason"], (ls.REASON_BAD_SIGN, ls.REASON_BAD_FORMAT))

    def test_foreign_key_signature_rejected(self):
        other = ls.mock_issue_activation_code("a-different-secret", self.fp, valid_days=30)
        st = self.svc.activate(other)
        self.assertFalse(st["licensed"])
        self.assertEqual(st["reason"], ls.REASON_BAD_SIGN)

    def test_invalid_format_rejected(self):
        for bad in ("", "hello", "TP1-only", "TP1-abc", "TP1-.", "TP1-x.y"):
            with self.subTest(bad=bad):
                st = self.svc.activate(bad)
                self.assertFalse(st["licensed"])
                self.assertEqual(st["reason"], ls.REASON_BAD_FORMAT)

    def test_device_mismatch_rejected(self):
        alien = ls.mock_issue_activation_code(self.SECRET, "f" * 64, valid_days=30)
        st = self.svc.activate(alien)
        self.assertFalse(st["licensed"])
        self.assertEqual(st["reason"], ls.REASON_DEVICE_MISMATCH)

    def test_expired_rejected(self):
        code = ls.mock_issue_activation_code(
            self.SECRET, self.fp,
            issued_at=_shift_days(-40), valid_days=30)
        st = self.svc.activate(code)
        self.assertFalse(st["licensed"])
        self.assertEqual(st["reason"], ls.REASON_EXPIRED)

    # ---------- 离线宽限 ----------

    def test_offline_grace_within_window(self):
        # 复验期限已过 3 天，但 activated/validated_at 仍被刷新 → 先看复验超期逻辑：
        # 构造：签发 10 天前，rb=签发后 5 天（已超期 5 天），宽限 7 天内 → 有效但 offline_grace
        issued = _shift_days(-10)
        code = ls.mock_issue_activation_code(self.SECRET, self.fp,
                                             issued_at=issued, valid_days=None,
                                             revalidate_after_days=5)
        # 手工注入状态：validated_at 设为 3 天前（模拟上次成功校验时间）
        st = self.svc.activate(code)
        self.assertTrue(st["licensed"])
        # 把 validated_at 拨回到 3 天前（仍在 7 天宽限内），rb 已超期 5 天
        state = self.svc._load_state()
        state["validated_at"] = _shift_days(-3)
        self.svc._save_state(state)
        st = self.svc.status()
        self.assertTrue(st["licensed"])
        self.assertTrue(st["offline_grace"])
        self.assertIn("离线宽限", st["message"])

    def test_offline_grace_exceeded(self):
        issued = _shift_days(-10)
        code = ls.mock_issue_activation_code(self.SECRET, self.fp,
                                             issued_at=issued, valid_days=None,
                                             revalidate_after_days=5)
        st = self.svc.activate(code)
        self.assertTrue(st["licensed"])
        state = self.svc._load_state()
        state["validated_at"] = _shift_days(-9)  # 距上次校验 9 天 > 7 天宽限
        self.svc._save_state(state)
        st = self.svc.status()
        self.assertFalse(st["licensed"])
        self.assertEqual(st["reason"], ls.REASON_GRACE_EXCEEDED)

    def test_validate_offline_alias(self):
        self.svc.activate(self._issue(valid_days=30))
        st = self.svc.validate_offline()
        self.assertTrue(st["licensed"])

    # ---------- 防时间回拨 ----------

    def test_clock_rollback_detected(self):
        st = self.svc.activate(self._issue(valid_days=30))
        self.assertTrue(st["licensed"])
        # 水位线拨到 2 天后（模拟"上次校验看到的未来时间"），当前时间即显著早于水位线
        state = self.svc._load_state()
        state["watermark"] = _shift_days(2)
        self.svc._save_state(state)
        st = self.svc.status()
        self.assertFalse(st["licensed"])
        self.assertEqual(st["reason"], ls.REASON_ROLLBACK)

    def test_small_drift_tolerated(self):
        self.svc.activate(self._issue(valid_days=30))
        state = self.svc._load_state()
        recent = (datetime.strptime(state["watermark"], time_utils.STORAGE_FORMAT)
                  - timedelta(seconds=120)).strftime(time_utils.STORAGE_FORMAT)
        state["watermark"] = recent
        self.svc._save_state(state)
        st = self.svc.status()
        self.assertTrue(st["licensed"])  # 120 秒 < 300 秒容忍，不误伤

    # ---------- 状态损坏与解除 ----------

    def test_corrupt_state(self):
        self.repo.set_setting(ls.LICENSE_STATE_KEY, "{not-json")
        st = self.svc.status()
        self.assertFalse(st["licensed"])
        self.assertEqual(st["reason"], ls.REASON_STATE_CORRUPT)

    def test_deactivate_clears(self):
        self.svc.activate(self._issue(valid_days=30))
        st = self.svc.deactivate()
        self.assertFalse(st["licensed"])
        self.assertEqual(st["reason"], ls.REASON_NOT_ACTIVATED)

    def test_secret_from_file(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".key", delete=False, encoding="utf-8") as fh:
            fh.write(self.SECRET)
            path = fh.name
        try:
            with mock.patch.dict(os.environ, {ls.ENV_SECRET: "", ls.ENV_SECRET_FILE: path}):
                code = ls.mock_issue_activation_code(self.SECRET, self.fp, valid_days=30)
                st = self.svc.activate(code)
                self.assertTrue(st["licensed"])
        finally:
            os.unlink(path)

    # ---------- 设备指纹模块 ----------

    def test_fingerprint_stable_and_hash_only(self):
        fp1 = device_id.device_fingerprint()
        fp2 = device_id.device_fingerprint()
        self.assertEqual(fp1, fp2)
        self.assertEqual(len(fp1), 64)
        int(fp1, 16)  # 全十六进制
        labels = device_id.raw_component_labels()
        self.assertTrue(all("MachineGuid" not in lb or lb == "Windows MachineGuid" for lb in labels))
        self.assertNotIn(fp1, "".join(labels))  # 标签不含指纹本身

    def test_bind_source_marked(self):
        st = self.svc.activate(self._issue(valid_days=30))
        self.assertIn(st["bind_source"], (device_id.SOURCE_WIN_MACHINE_GUID,
                                          device_id.SOURCE_FALLBACK))

    # ---------- 安全：消息不泄露密钥/令牌原文 ----------

    def test_error_messages_do_not_leak_secret(self):
        try:
            ls.mock_issue_activation_code("", self.fp)
        except ls.LicenseError as exc:
            self.assertNotIn(self.SECRET, str(exc))
        code = self._issue(valid_days=30)
        bad = code[:-3] + "xxx"
        st = self.svc.activate(bad)
        self.assertNotIn(code, st.get("message", ""))
        self.assertNotIn(self.SECRET, st.get("message", ""))


if __name__ == "__main__":
    unittest.main()
