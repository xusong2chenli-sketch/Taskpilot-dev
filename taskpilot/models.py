from dataclasses import dataclass
from typing import Optional

@dataclass
class Task:
    id: Optional[int] = None
    external_task_id: Optional[str] = None
    wxid: str = ""
    group_name: str = ""
    message: str = ""
    scheduled_at: str = ""
    status: str = "pending"
    source: str = "manual"
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

@dataclass
class SendResult:
    success: bool
    detail: str
    simulated: bool = True
    retryable: bool = True  # 失败是否可重试；不可重试错误（如账号未注册/停用、内容非法）直接终态

@dataclass
class WxAccount:
    """wxid 账号信息（仅信息管理，不代表已实现真实企微多账号切换）。"""
    id: Optional[int] = None
    wxid: str = ""
    display_name: str = ""
    enabled: bool = True
    note: str = ""
    instance_tag: str = ""  # 预留：未来多企微实例/多账号归属标记
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
