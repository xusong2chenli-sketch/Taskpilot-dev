"""API Key 本地安全存储（TP-API-001-R1，0.1.8-R1）。

Windows DPAPI（CryptProtectData / CryptUnprotectData，当前用户范围）：
- 加密结果 base64 后存 app_settings 配置 JSON（零迁移）；
- 仅同一 Windows 用户可解密；换机/换用户解密失败时**如实返回失败**，
  绝不静默回退明文冒充安全。
- DPAPI 不可用（非 Windows / API 调用失败）时回退明文存储，
  调用方必须把 key_encrypted=False 如实展示为风险，不得把 UI 掩码说成加密。

安全约定：本模块任何日志/异常不包含 Key 原文或密文全文。
"""
import base64
import ctypes
import logging
import sys
from ctypes import wintypes

logger = logging.getLogger(__name__)

DPAPI_AVAILABLE = sys.platform == "win32"

# CryptProtectData 标志：仅当前用户可解密（不加 UI 提示，避免后台弹窗）
CRYPTPROTECT_UI_FORBIDDEN = 0x01


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _DataBlob:
    buf = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _crypt_protect(data: bytes) -> bytes:
    blob_in = _blob(data)
    blob_out = _DataBlob()
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(blob_in), None, None, None, None,
        CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out))
    if not ok:
        raise OSError("CryptProtectData 调用失败（错误码 %s）" % ctypes.GetLastError())
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _crypt_unprotect(data: bytes) -> bytes:
    blob_in = _blob(data)
    blob_out = _DataBlob()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None,
        CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out))
    if not ok:
        raise OSError("CryptUnprotectData 调用失败（错误码 %s）" % ctypes.GetLastError())
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def protect_secret(plaintext: str) -> tuple:
    """加密保存。返回 (存储文本, 是否已加密)。

    成功 → (base64 密文, True)；DPAPI 不可用/失败 → (原文, False)，
    调用方必须如实标记明文风险。空串原样返回 (\"\", False)。"""
    text = str(plaintext or "")
    if not text:
        return "", False
    if DPAPI_AVAILABLE:
        try:
            cipher = _crypt_protect(text.encode("utf-8"))
            return base64.b64encode(cipher).decode("ascii"), True
        except Exception as exc:
            logger.warning("DPAPI 加密失败，回退明文存储（须向用户明示风险）：%s", exc)
    return text, False


def unprotect_secret(stored: str, encrypted: bool) -> tuple:
    """解密读取。返回 (明文, 是否读取成功)。

    未加密存储 → 原样返回；加密存储解密失败（换用户/换机/数据损坏）→
    (\"\", False)，由调用方提示重新填写，绝不猜测或返回密文。"""
    text = str(stored or "")
    if not text:
        return "", True
    if not encrypted:
        return text, True
    if not DPAPI_AVAILABLE:
        logger.warning("当前系统无 DPAPI，无法解密已加密密钥（须重新填写）")
        return "", False
    try:
        cipher = base64.b64decode(text.encode("ascii"), validate=True)
        return _crypt_unprotect(cipher).decode("utf-8"), True
    except Exception as exc:
        logger.warning("DPAPI 解密失败（可能更换了 Windows 用户或设备）：%s", exc)
        return "", False