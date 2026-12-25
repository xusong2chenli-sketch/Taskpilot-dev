# -*- coding: utf-8 -*-
"""TP-SXJOB-REALSEND：企业微信 UI 自动化真实发送器（模拟人工键鼠发送）。

流程参照项目负责人提供的成功客户端设计（C# PullSource/ToolSender 同构）：
    ActivateWecom（找回企微主窗口并置前台）
    → Ctrl+F 聚焦搜索框 → Ctrl+A 清空旧词 → 剪贴板粘贴群名 → 等待搜索
    → Enter 打开首个匹配会话
    → 前台二次校验（失败即中止，此时尚未发送任何内容）
    → 剪贴板粘贴消息正文 → Enter 提交
    → 本地 CSV 审计（只记时间/群名/长度/结果，不记消息正文）

安全边界（与既有守卫叠加，不替代）：
- 仅当「系统设置 → 启用真实发送」开启时调度器才会路由到本发送器；
- 外层 GuardedSender 的节点 wxid 精确匹配校验照常生效；
- 群名必须经群映射解析为已确认的实际企微群名，未映射一律拒绝（不猜测）；
- 中止均发生在 Enter 提交之前 → 明确"未发送"可安全重试；
- 提交之后出现异常 → 抛出交由调度层转 needs_review 人工核验，绝不自动重发；
- 全局互斥锁：同一时刻只允许一次 UI 自动化，防止键鼠事件交叉污染。
"""
import csv
import ctypes
import logging
import os
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from ..models import SendResult

logger = logging.getLogger(__name__)

# ---- Win32 常量 ----
VK_CONTROL = 0x11
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
VK_A = 0x41
VK_F = 0x46
VK_V = 0x56
KEYEVENTF_KEYUP = 0x0002
SW_RESTORE = 9
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

_send_lock = threading.Lock()  # UI 自动化全局互斥


def _declare(win_dll, name, restype, argtypes):
    """显式声明 Win32 函数签名。

    64 位下 ctypes 默认按 32 位 int 处理返回值/参数，指针与句柄（HGLOBAL、
    HWND、GlobalLock 地址）会被截断——此前剪贴板写入"成功"但数据无效、
    Ctrl+V 粘贴为空即此根因，必须逐函数声明。"""
    fn = getattr(win_dll, name)
    fn.restype = restype
    fn.argtypes = argtypes
    return fn


class Win32WeComDriver:
    """真实键鼠/窗口原语（Windows）。测试用假驱动替换本类即可，无需真机。"""

    def __init__(self, search_wait_s=0.9, key_gap_s=0.05):
        self.search_wait_s = search_wait_s
        self.key_gap_s = key_gap_s
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        u, k = self._user32, self._kernel32
        _declare(u, "FindWindowW", wintypes.HWND, [wintypes.LPCWSTR, wintypes.LPCWSTR])
        _declare(u, "ShowWindow", ctypes.c_int, [wintypes.HWND, ctypes.c_int])
        _declare(u, "IsIconic", wintypes.BOOL, [wintypes.HWND])
        _declare(u, "SetForegroundWindow", wintypes.BOOL, [wintypes.HWND])
        _declare(u, "GetForegroundWindow", wintypes.HWND, [])
        _declare(u, "GetWindowTextW", ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int])
        _declare(u, "GetClassNameW", ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int])
        _declare(u, "keybd_event", None, [wintypes.BYTE, wintypes.BYTE,
                                          wintypes.UINT, ctypes.c_ulonglong])
        _declare(u, "OpenClipboard", wintypes.BOOL, [wintypes.HWND])
        _declare(u, "EmptyClipboard", wintypes.BOOL, [])
        _declare(u, "IsClipboardFormatAvailable", wintypes.BOOL, [wintypes.UINT])
        _declare(u, "GetClipboardData", wintypes.HANDLE, [wintypes.UINT])
        _declare(u, "SetClipboardData", wintypes.HANDLE, [wintypes.UINT, wintypes.HANDLE])
        _declare(u, "CloseClipboard", wintypes.BOOL, [])
        _declare(k, "GlobalAlloc", wintypes.HGLOBAL, [wintypes.UINT, ctypes.c_size_t])
        _declare(k, "GlobalLock", wintypes.LPVOID, [wintypes.HGLOBAL])
        _declare(k, "GlobalUnlock", wintypes.BOOL, [wintypes.HGLOBAL])

    # -- 窗口 --
    def find_wecom(self):
        for title in ("企业微信", "WeCom"):
            hwnd = self._user32.FindWindowW(None, title)
            if hwnd:
                return hwnd
        for cls in ("WeWorkWindow", "wxwork_main_frame"):
            hwnd = self._user32.FindWindowW(cls, None)
            if hwnd:
                return hwnd
        return 0

    def activate(self, hwnd):
        self._user32.ShowWindow(hwnd, SW_RESTORE)
        return bool(self._user32.SetForegroundWindow(hwnd))

    def ensure_foreground(self, hwnd):
        """窗口若被最小化则恢复，并重新置前台（实测：打开会话后企微窗口
        可能被收起，直接粘贴会落空）。"""
        if self._user32.IsIconic(hwnd):
            self._user32.ShowWindow(hwnd, SW_RESTORE)
            time.sleep(0.2)
        self._user32.SetForegroundWindow(hwnd)
        time.sleep(0.2)

    def is_foreground_wecom(self):
        hwnd = self._user32.GetForegroundWindow()
        if not hwnd:
            return False
        buf = ctypes.create_unicode_buffer(256)
        self._user32.GetWindowTextW(hwnd, buf, 256)
        cls = ctypes.create_unicode_buffer(256)
        self._user32.GetClassNameW(hwnd, cls, 256)
        text = (buf.value or "") + (cls.value or "")
        return ("企业微信" in text) or ("WeCom" in text) or ("WeWork" in text) \
            or ("wxwork" in text.lower())

    # -- 键盘 --
    def press(self, vk):
        self._user32.keybd_event(vk, 0, 0, 0)
        time.sleep(self.key_gap_s)
        self._user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(self.key_gap_s)

    def combo(self, vk):
        self._user32.keybd_event(VK_CONTROL, 0, 0, 0)
        time.sleep(self.key_gap_s)
        self._user32.keybd_event(vk, 0, 0, 0)
        time.sleep(self.key_gap_s)
        self._user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        self._user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(self.key_gap_s)

    def enter(self):
        self.press(VK_RETURN)

    def esc(self):
        self.press(VK_ESCAPE)

    # -- 剪贴板 --
    def clipboard_set_text(self, text):
        data = (text + "\0").encode("utf-16-le")
        if not self._user32.OpenClipboard(None):
            raise OSError(f"OpenClipboard 失败 err={ctypes.get_last_error()}")
        try:
            self._user32.EmptyClipboard()
            h = self._kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not h:
                raise OSError("GlobalAlloc 失败")
            p = self._kernel32.GlobalLock(h)
            if not p:
                raise OSError("GlobalLock 失败")
            try:
                ctypes.memmove(p, data, len(data))
            finally:
                self._kernel32.GlobalUnlock(h)
            if not self._user32.SetClipboardData(CF_UNICODETEXT, h):
                raise OSError("SetClipboardData 失败")
        finally:
            self._user32.CloseClipboard()
        # 读回校验：确认系统剪贴板确实携带目标文本（防止"写入成功但数据
        # 无效"的假成功——此前 64 位句柄截断即属此类）。
        if not self.clipboard_has_text(text):
            raise OSError("剪贴板写入后读回校验失败（内容未生效）")

    def clipboard_has_text(self, expect: str) -> bool:
        if not self._user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return False
        if not self._user32.OpenClipboard(None):
            return False
        try:
            h = self._user32.GetClipboardData(CF_UNICODETEXT)
            if not h:
                return False
            p = self._kernel32.GlobalLock(h)
            if not p:
                return False
            try:
                buf = ctypes.cast(p, ctypes.c_wchar_p).value or ""
                return buf.startswith(expect[:min(len(expect), 32)])
            finally:
                self._kernel32.GlobalUnlock(h)
        finally:
            self._user32.CloseClipboard()

    def wait(self, seconds):
        time.sleep(seconds)


class AutoWeComSender:
    """按上述流程真实发送消息到企业微信群。driver 可注入（测试用假驱动）。"""

    def __init__(self, driver=None, audit_path=None):
        self._driver = driver
        self.audit_path = Path(audit_path) if audit_path else \
            Path(os.path.expanduser("~")) / ".taskpilot" / "real_send_audit.csv"

    @property
    def driver(self):
        # 懒加载：构造调度器不触碰 Win32 API，首次真实发送才初始化驱动
        if self._driver is None:
            self._driver = Win32WeComDriver()
        return self._driver

    # -- 审计（不记正文） --
    def _audit(self, group, length, ok, note):
        try:
            self.audit_path.parent.mkdir(parents=True, exist_ok=True)
            new = not self.audit_path.exists()
            with self.audit_path.open("a", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["time", "group", "msg_len", "result", "note"])
                w.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            group, length, "OK" if ok else "FAIL", note])
        except OSError as exc:
            logger.warning("真实发送审计写入失败（不影响发送结果）：%s", exc)

    def send(self, wxid, group_name, message) -> SendResult:
        group = str(group_name or "").strip()
        text = str(message or "").strip()
        if not group or not text:
            self._audit(group, len(text), False, "内容为空")
            return SendResult(False, "[真实发送中止] 群名称或消息内容为空",
                              simulated=False, retryable=False)
        drv = self.driver
        if not _send_lock.acquire(timeout=10):
            return SendResult(False, "[真实发送中止] 另一发送正在进行（键鼠互斥等待超时）",
                              simulated=False, retryable=True)
        submitted = False
        try:
            hwnd = drv.find_wecom()
            if not hwnd:
                self._audit(group, len(text), False, "企微窗口未找到")
                return SendResult(False,
                                  "[真实发送中止] 未找到企业微信窗口：请确认已登录并保持运行",
                                  simulated=False, retryable=True)
            drv.activate(hwnd)
            drv.wait(0.3)
            # 搜索并打开目标群会话（Ctrl+F → 清空 → 粘贴群名 → Enter）
            drv.combo(VK_F)
            drv.wait(0.3)
            drv.combo(VK_A)
            drv.clipboard_set_text(group)
            drv.combo(VK_V)
            drv.wait(drv.search_wait_s)
            drv.enter()
            drv.wait(0.7)
            # 参考实现要点：不发 Esc（企微主界面按 Esc 会把窗口收起/最小化，
            # 实测发送后窗口消失即此因）；打开会话后直接重新激活窗口
            # （SW_RESTORE+置前台，最小化时先还原），再做前台二次校验。
            drv.ensure_foreground(hwnd)
            # 前台二次校验（此时尚未提交消息，中止＝确定未发送）
            if not drv.is_foreground_wecom():
                self._audit(group, len(text), False, "前台校验失败")
                return SendResult(False,
                                  "[真实发送中止] 前台窗口二次校验失败，已中止（未发送）",
                                  simulated=False, retryable=True)
            # 粘贴正文并提交
            drv.clipboard_set_text(text)
            drv.combo(VK_V)
            drv.wait(0.2)
            # 自最终 Enter 起视为"结果不确定区"：按 Enter 过程中任何异常都
            # 可能已把消息发出 → 抛出交由调度层转 needs_review，绝不重发。
            submitted = True
            drv.enter()
        except Exception as exc:  # noqa: BLE001
            if submitted:
                # Enter 已按下后出错 → 结果不确定：抛出交由调度层转 needs_review，绝不重发
                self._audit(group, len(text), False, f"提交后不确定：{exc}")
                raise RuntimeError(f"真实发送结果不确定（可能已发出）：{exc}") from exc
            self._audit(group, len(text), False, f"发送前异常：{exc}")
            return SendResult(False, f"[真实发送中止] 发送前异常（未发送）：{exc}",
                              simulated=False, retryable=True)
        finally:
            _send_lock.release()
        self._audit(group, len(text), True, "已提交")
        logger.info("真实发送已提交：群=%s 长度=%s", group, len(text))
        return SendResult(True,
                          f"[真实发送] 目标群={group}；消息长度={len(text)}；"
                          "已按 Enter 提交，请到群内核对实际显示。",
                          simulated=False)
