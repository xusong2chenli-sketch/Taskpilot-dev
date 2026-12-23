"""统一状态标签组件（TP-UI-STD-002 §6，0.2.0 视觉重构）。

STATUS_LABELS/status_label 的唯一定义处（main_window 从此导入，保持旧命名空间兼容）。
颜色类别由 styles.theme.STATUS_KIND 决定：成功绿/等待橙/失败红/普通灰/发送中蓝。
"""
from PySide6.QtWidgets import QLabel
from ..styles import theme

# 状态中文显示映射（0.1.2 新增 sending/retry_wait；0.1.5 新增 needs_review；
# 0.1.6 新增外部状态映射落点 paused/stopped/completed/cancelled，均不可被调度领取）
STATUS_LABELS = {"pending": "待发送", "sending": "发送中", "retry_wait": "等待重试",
                 "simulated": "已模拟发送", "failed": "失败", "needs_review": "待人工核验",
                 "paused": "已暂停", "stopped": "已停止", "completed": "已完成", "cancelled": "已取消"}


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def status_kind(status: str) -> str:
    return theme.STATUS_KIND.get(status, "neutral")


def make_badge(status: str, text: str = None) -> QLabel:
    """状态标签：统一圆角药丸样式（QSS badge 属性），文字默认取状态中文名。"""
    label = QLabel(text if text is not None else status_label(status))
    label.setProperty("badge", status_kind(status))
    return label


def make_text_badge(text: str, kind: str = "neutral") -> QLabel:
    """任意文字的状态标签（连接状态/启用状态等非任务状态场景）。"""
    label = QLabel(text)
    label.setProperty("badge", kind)
    return label


def make_platform_chip(platform: str) -> QLabel:
    """平台品牌胶囊：hnwb 蓝 / sxjob 橙（TP-UI-STD-002 任务列表平台列）。"""
    label = QLabel(platform)
    if "hnwb" in platform.lower():
        label.setProperty("platformChip", "hnwb")
    elif "sxjob" in platform.lower():
        label.setProperty("platformChip", "sxjob")
    else:
        label.setProperty("badge", "primary")
    return label
