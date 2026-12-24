"""设备指纹（TP-LIC-001 单机绑定基础）。

设计要点：
- 只持久化硬件标识的**单向哈希**，绝不保存/输出原始 MachineGuid、序列号等敏感串
  （任务书 §59：不得硬编码/落盘设备敏感标识）。
- 主锚点：Windows HKLM MachineGuid（随重装系统会变化、同机稳定；普通用户可读）。
- 回退：非 Windows（开发/联调环境）用 MAC + 平台 + 架构组合，标记为非生产绑定来源。
- 加固定盐做哈希，防彩虹表反查；盐为公开常量、非密钥。
- 提供来源标记，便于上层区分"生产绑定（MachineGuid）"与"开发回退绑定"，
  回退来源的授权在 UI/报告中必须如实标注为弱绑定（不得声称生产级硬件锁定）。
"""
import hashlib
import platform
import sys
import uuid

# 固定哈希盐（公开常量，仅防碰撞/反查，非机密）
_FP_SALT = "taskpilot.device.fingerprint.v1"

# 来源常量（写入授权 claims 与状态，供上层如实展示绑定强度）
SOURCE_WIN_MACHINE_GUID = "windows_machine_guid"
SOURCE_FALLBACK = "dev_fallback"


def _windows_machine_guid() -> str:
    """读取 HKLM\\SOFTWARE\\Microsoft\\Cryptography\\MachineGuid（普通用户可读）。

    任何异常（权限/键缺失/非注册表平台）返回空串，由调用方回退，绝不抛出。"""
    if sys.platform != "win32":
        return ""
    try:
        import winreg  # 仅 Windows 存在

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as key:
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
            return str(value).strip().lower()
    except Exception:  # noqa: BLE001 —— 任何读取失败都安全回退，不得中断授权流程
        return ""


def _fallback_components() -> list:
    comps = []
    node = uuid.getnode()
    if node:
        comps.append("mac:" + format(node, "012x"))
    comps.append("os:" + str(sys.platform))
    comps.append("arch:" + str(platform.machine()))
    return comps


def raw_component_labels() -> list:
    """返回指纹构成的**脱敏类别标签**（不含任何原始值），供报告/审计展示构成来源。

    绝不返回原始 MachineGuid/MAC，只返回来源种类。"""
    if _windows_machine_guid():
        return ["Windows MachineGuid"]
    return ["MAC", "platform", "machine"]


def fingerprint_source() -> str:
    return SOURCE_WIN_MACHINE_GUID if _windows_machine_guid() else SOURCE_FALLBACK


def device_fingerprint() -> str:
    """当前设备指纹哈希（十六进制，64 位）。同机稳定，换机/换系统变化。

    仅返回哈希，不暴露原始标识。"""
    mg = _windows_machine_guid()
    if mg:
        base = SOURCE_WIN_MACHINE_GUID + "|" + mg
    else:
        base = SOURCE_FALLBACK + "|" + "|".join(_fallback_components())
    return hashlib.sha256(((_FP_SALT + "|" + base)).encode("utf-8")).hexdigest()


def device_id_short() -> str:
    """设备指纹前 8 位，用于 UI 展示与人工核对（不泄露可反查的完整哈希前缀）。"""
    return device_fingerprint()[:8]
