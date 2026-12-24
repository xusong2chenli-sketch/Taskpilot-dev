"""软件授权服务（TP-LIC-001：一机一码 + 离线宽限 + 防时间回拨）。

真实边界（必须如实向 UI/报告声明）：
- 授权服务器尚未部署，本模块的"签发"由本地 **模拟签发器**（mock_issue_activation_code）
  完成，激活码来源标记恒为 "mock"。UI 与交付文档必须显示"模拟签发，非生产授权"。
- 校验为自包含 HMAC-SHA256 签名令牌：签名密钥只从环境变量
  TASKPILOT_LICENSE_SECRET（或 TASKPILOT_LICENSE_SECRET_FILE 指向的本地密钥文件）
  加载，**绝不硬编码、绝不写入 Git、绝不明文落库**。
- 密钥未配置时服务退化为占位模式（沿用旧行为）：不校验、不激活，status 如实返回
  mode="placeholder"，绝不显示虚假已授权。
- 设备绑定使用 device_id.device_fingerprint()（单向哈希，不落原始敏感串）；
  非 Windows 环境为开发回退绑定，状态中如实标记 bind_source。
- 防时间回拨：持久化单调时间水位线（最近一次校验看到的业务时间），
  当前业务时间早于水位线（超出容忍漂移）即判定回拨并暂停授权。
- 离线宽限：令牌可携带 revalidate_by（服务器复验期限，模拟签发器写入）；
  超过复验期限后进入 OFFLINE_GRACE_DAYS（7 天）宽限，宽限内保持有效并标记
  offline_grace，超期即挂起，需重新联网（当前为重新激活）续验。

状态持久化走 repository.get_setting/set_setting（JSON 字符串），key = LICENSE_STATE_KEY。
"""
import base64
import hashlib
import hmac
import json
import os

from .. import time_utils
from .device_id import (SOURCE_FALLBACK, SOURCE_WIN_MACHINE_GUID,
                        device_fingerprint, fingerprint_source)
from .security_store import SecretStoreError  # noqa: F401  统一异常语义引用

LICENSE_STATE_KEY = "license_state"
TOKEN_VERSION = 1
OFFLINE_GRACE_DAYS = 7
# 时钟回拨容忍（分钟）：NTP 微调不至于误伤
ROLLBACK_TOLERANCE_SECONDS = 300
ENV_SECRET = "TASKPILOT_LICENSE_SECRET"
ENV_SECRET_FILE = "TASKPILOT_LICENSE_SECRET_FILE"

# 校验结果 reason 常量（UI/测试据此展示，不得虚构）
REASON_OK = "ok"
REASON_NOT_ACTIVATED = "not_activated"
REASON_NO_SECRET = "signing_key_missing"
REASON_BAD_FORMAT = "activation_code_format_invalid"
REASON_BAD_SIGN = "signature_invalid"
REASON_DEVICE_MISMATCH = "device_fingerprint_mismatch"
REASON_EXPIRED = "license_expired"
REASON_ROLLBACK = "clock_rollback_detected"
REASON_GRACE_EXCEEDED = "offline_grace_exceeded"
REASON_STATE_CORRUPT = "state_corrupted"


class LicenseError(Exception):
    """激活/校验过程中的可预期业务错误（消息不含密钥与令牌原文）。"""


class CodeFormatError(LicenseError):
    """激活码格式/载荷无效。"""


class SignatureError(LicenseError):
    """激活码签名校验失败（篡改或异密钥）。"""


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text.encode("ascii") + pad.encode("ascii"))


def _sign(secret: bytes, payload_b64: str) -> str:
    return _b64e(hmac.new(secret, payload_b64.encode("ascii"), hashlib.sha256).digest())


def _load_secret() -> bytes:
    """加载签发/校验密钥。未配置返回 None（占位模式），绝不内置默认密钥。"""
    raw = os.environ.get(ENV_SECRET, "").strip()
    if not raw:
        path = os.environ.get(ENV_SECRET_FILE, "").strip()
        if path and os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    raw = fh.read().strip()
            except OSError:
                raw = ""
    if not raw:
        return None
    return hashlib.sha256(("taskpilot.license.keyscope.v1|" + raw).encode("utf-8")).digest()


def mock_issue_activation_code(secret_text: str, device_fp: str,
                               valid_days=None, revalidate_after_days=None,
                               issued_at=None, edition: str = "standard") -> str:
    """**模拟签发器**（绝非生产授权服务器）。

    在授权服务器部署前，用与客户端相同的密钥在本地签发带签名的激活码，
    用于功能验证。令牌 src 恒为 "mock"，UI/报告必须如实标记为模拟签发。

    secret_text: 与 TASKPILOT_LICENSE_SECRET 同值的密钥文本
    device_fp:   目标设备指纹（device_fingerprint() 返回值）
    valid_days:  有效天数；None 表示长期有效（exp=null）
    revalidate_after_days: 服务器复验期限天数；None 表示无复验要求
    issued_at:   签发时间字符串（测试注入用），默认当前业务时间
    """
    if not secret_text:
        raise LicenseError("模拟签发需要密钥，禁止使用空密钥签发")
    secret = hashlib.sha256(
        ("taskpilot.license.keyscope.v1|" + secret_text).encode("utf-8")).digest()
    from datetime import datetime, timedelta
    if issued_at:
        base_dt = datetime.strptime(issued_at, time_utils.STORAGE_FORMAT)
    else:
        base_dt = time_utils.business_now()
    issued = base_dt.strftime(time_utils.STORAGE_FORMAT)

    def _plus(days):
        return (base_dt + timedelta(days=int(days))).strftime(time_utils.STORAGE_FORMAT)

    payload = {
        "v": TOKEN_VERSION,
        "cid": _b64e(hashlib.sha256((secret_text + "|" + device_fp + "|" + issued).encode("utf-8")).digest()[:9]),
        "dev": device_fp,
        "iss": issued,
        "exp": _plus(valid_days) if valid_days is not None else None,
        "rb": _plus(revalidate_after_days) if revalidate_after_days is not None else None,
        "src": "mock",
        "edition": edition,
    }
    payload_b64 = _b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return "TP1-" + payload_b64 + "." + _sign(secret, payload_b64)


def parse_activation_code(code: str, secret: bytes):
    """解析并验签激活码，返回 payload dict；失败抛 CodeFormatError / SignatureError。

    异常消息不含密钥与令牌原文。"""
    text = str(code or "").strip()
    if not text.startswith("TP1-") or "." not in text:
        raise CodeFormatError("激活码格式无效（应为 TP1 前缀令牌）")
    body = text[4:]
    payload_b64, _, sig = body.partition(".")
    if not payload_b64 or not sig:
        raise CodeFormatError("激活码格式无效（缺少载荷或签名段）")
    try:
        payload_bytes = _b64d(payload_b64)
    except Exception:  # noqa: BLE001
        raise CodeFormatError("激活码格式无效（载荷段非 Base64URL）") from None
    expect = _sign(secret, payload_b64)
    if not hmac.compare_digest(expect, sig):
        raise SignatureError("激活码签名校验失败（令牌被篡改或非本密钥签发）")
    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
        assert isinstance(payload, dict) and payload.get("v") == TOKEN_VERSION
    except Exception:  # noqa: BLE001
        raise CodeFormatError("激活码载荷解析失败") from None
    return payload


def _reason_for(exc: LicenseError) -> str:
    return REASON_BAD_SIGN if isinstance(exc, SignatureError) else REASON_BAD_FORMAT


def _now_str() -> str:
    return time_utils.business_now_str()


class LicenseService:
    """软件授权服务。占位（未配置密钥）与模拟签发（已配置密钥）两种真实模式。"""

    OFFLINE_GRACE_DAYS = OFFLINE_GRACE_DAYS

    def __init__(self, repo):
        self.repo = repo

    # ---------- 持久化 ----------

    def _load_state(self):
        raw = self.repo.get_setting(LICENSE_STATE_KEY)
        if not raw:
            return None
        try:
            state = json.loads(raw)
            if isinstance(state, dict) and "token" in state:
                return state
        except (ValueError, TypeError):
            pass
        return {"_corrupt": True}

    def _save_state(self, state: dict):
        self.repo.set_setting(LICENSE_STATE_KEY, json.dumps(state, ensure_ascii=False, sort_keys=True))

    def _clear_state(self):
        self.repo.set_setting(LICENSE_STATE_KEY, "")

    # ---------- 激活 ----------

    def activate(self, activation_code: str) -> dict:
        """激活：验签 + 设备绑定校验 + 有效期校验，通过则持久化授权记录。

        返回 status() 同构结果。任何一步失败都不写入有效状态。"""
        secret = _load_secret()
        if secret is None:
            raise LicenseError("校验密钥未配置（环境变量 %s），无法激活；"
                               "授权服务器尚未部署，请先由项目负责人配置模拟签发密钥。" % ENV_SECRET)
        try:
            payload = parse_activation_code(activation_code, secret)
        except LicenseError as exc:
            return self._fail(_reason_for(exc), str(exc))
        now = _now_str()
        if payload.get("dev") != device_fingerprint():
            return self._fail(REASON_DEVICE_MISMATCH,
                              "激活码绑定的设备与本机指纹不符，禁止跨机使用。")
        if payload.get("exp") and now > payload["exp"]:
            return self._fail(REASON_EXPIRED, "授权已过期（签发时有效期已过）。")
        state = {
            "token": str(activation_code).strip(),
            "validated_at": now,
            "watermark": now,
            "activated_at": now,
        }
        self._save_state(state)
        return self.status()

    def deactivate(self) -> dict:
        """解除本机激活记录（不删除历史迭代记录，仅清授权状态）。"""
        self._clear_state()
        return self.status()

    def _fail(self, reason, message):
        return {"licensed": False, "reason": reason, "message": message,
                "mode": self._mode_hint()}

    def _mode_hint(self):
        return "mock-issuance" if _load_secret() is not None else "placeholder"

    # ---------- 校验 ----------

    def _validate_payload(self, state):
        secret = _load_secret()
        if secret is None:
            return None, REASON_NO_SECRET, "校验密钥未配置，无法验证本机授权记录。"
        try:
            payload = parse_activation_code(state.get("token", ""), secret)
        except LicenseError as exc:
            reason = _reason_for(exc)
            return None, reason, str(exc)
        if payload.get("dev") != device_fingerprint():
            return None, REASON_DEVICE_MISMATCH, "本机设备指纹与授权绑定不一致（硬件变化或迁移）。"
        return payload, REASON_OK, ""

    def status(self, persist: bool = True) -> dict:
        """当前授权状态。任何结论均来自实际校验，绝不乐观默认。

        persist=False 为只读模式（工作台高频刷新用）：不回写水位线/校验基线，
        避免频繁落库；激活页等低频入口使用默认 persist=True。"""
        mode = self._mode_hint()
        base = {"mode": mode, "licensed": False, "reason": REASON_NOT_ACTIVATED,
                "message": "尚未激活（无本机授权记录）。",
                "server": "未接入（授权服务器尚未部署，签发为本地模拟）",
                "bind_source": fingerprint_source()}
        state = self._load_state()
        if state is None:
            return base
        if state.get("_corrupt"):
            base.update({"reason": REASON_STATE_CORRUPT,
                         "message": "本机授权记录损坏，请重新激活。"})
            return base

        now = _now_str()
        payload, reason, message = self._validate_payload(state)
        if payload is None:
            base.update({"reason": reason, "message": message})
            return base

        # 防时间回拨：当前时间显著早于水位线 → 挂起（不更新水位线）
        watermark = str(state.get("watermark") or "")
        if watermark and self._diff_seconds(now, watermark) < -ROLLBACK_TOLERANCE_SECONDS:
            base.update({"reason": REASON_ROLLBACK,
                         "message": "检测到系统时间早于上次校验时间（回拨 %s），授权已暂停；"
                                    "请恢复正确时间或重新联网激活。" % self._fmt_delta(now, watermark)})
            return base

        # 有效期
        exp = payload.get("exp")
        if exp and now > exp:
            if persist:
                self._advance_watermark(state, now)
            base.update({"reason": REASON_EXPIRED, "payload": payload,
                         "message": "授权有效期已过（%s）。" % exp})
            return base

        # 服务器复验期限与离线宽限（服务器未部署 → 复验即重新激活）
        rb = payload.get("rb")
        offline_grace = False
        if rb and now > rb:
            last_ok = str(state.get("validated_at") or rb)
            if self._diff_seconds(now, last_ok) > (OFFLINE_GRACE_DAYS + 0) * 86400:
                if persist:
                    self._advance_watermark(state, now)
                base.update({"reason": REASON_GRACE_EXCEEDED, "payload": payload,
                             "message": "已超过复验期限 %s 且超出 %d 天离线宽限，"
                                        "授权暂停，需重新激活续验。" % (rb, OFFLINE_GRACE_DAYS)})
                return base
            offline_grace = True
        else:
            # 正常路径：刷新复验基线时间（每 6 小时最多写一次，避免频繁 IO）
            if persist and self._diff_seconds(now, last_check := str(state.get("validated_at") or "")) > 21600:
                state["validated_at"] = now
        if persist:
            self._advance_watermark(state, now)

        base.update({
            "licensed": True,
            "reason": REASON_OK,
            "payload": payload,
            "expires_at": exp,
            "revalidate_by": rb,
            "offline_grace": offline_grace,
            "device_bound": True,
            "device_id_short": device_fingerprint()[:8],
            "activated_at": state.get("activated_at"),
            "message": ("模拟签发授权有效（离线宽限中，需尽快重新激活续验）"
                        if offline_grace else "模拟签发授权有效（非生产授权服务器）"),
        })
        return base

    def validate_offline(self) -> dict:
        """离线校验入口（TP-LIC-001 §60）：不依赖任何网络，仅本地验签+水位线+宽限。

        当前签发即为本地令牌，等价于完整 status()；保留独立方法供调度/发送前门控调用。"""
        return self.status()

    # ---------- 时间工具 ----------

    @staticmethod
    def _parse(ts: str):
        from datetime import datetime
        try:
            return datetime.strptime(ts, time_utils.STORAGE_FORMAT)
        except (ValueError, TypeError):
            return None

    def _diff_seconds(self, a: str, b: str) -> int:
        da, db = self._parse(a), self._parse(b)
        if da is None or db is None:
            return 0
        return int((da - db).total_seconds())

    def _fmt_delta(self, now: str, watermark: str) -> str:
        secs = abs(self._diff_seconds(now, watermark))
        if secs >= 86400:
            return "%.1f 天" % (secs / 86400)
        if secs >= 3600:
            return "%.1f 小时" % (secs / 3600)
        return "%d 分钟" % (secs // 60)

    def _advance_watermark(self, state: dict, now: str):
        """推进单调时间水位线并落库（校验基线 validated_at 的刷新也一并持久化）。"""
        if self._diff_seconds(now, str(state.get("watermark") or "")) > 0:
            state["watermark"] = now
        self._save_state(state)
