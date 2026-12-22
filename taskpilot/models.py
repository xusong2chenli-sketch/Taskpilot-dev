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
    # 0.1.6 v6（TP-016）：外部任务标准字段（默认值保持手工任务旧行为）
    title: str = ""
    external_status: str = "pending"
    external_created_at: Optional[str] = None
    external_updated_at: Optional[str] = None
    synced_at: Optional[str] = None
    sync_error: Optional[str] = None

@dataclass
class ExternalTask:
    """外部平台任务标准对象（0.1.6 TP-016 §4）。

    统一中间表示：适配器把平台原始记录转换为本对象，同步引擎只认本对象。
    **字段名是 TaskPilot 自己的标准约定，不是真实平台 API 的字段名**——
    真实字段映射必须等项目方提供正式 API 文档后在适配器内实现，
    不得因名称相似就假定真实接口字段与类型。
    """
    external_task_id: str = ""       # 外部任务唯一编号（平台内唯一；跨平台去重键=platform:id）
    platform: str = ""               # 平台来源（TP-API-001-R2：hnwb/sxjob；空=旧记录兼容）
    title: str = ""                  # 任务标题（展示用，不替代外部编号）
    wxid: str = ""                   # 任务所属节点（单机单节点精确匹配）
    group_name: str = ""             # 外部平台原始群名称（≠实际企微群名，映射另行配置）
    message: str = ""                # 发送内容
    scheduled_at: str = ""           # 计划发送时间（本地时间标准格式）
    status: str = "pending"          # 外部任务状态（pending/paused/stopped/completed/cancelled/未知）
    source: str = "api"              # 任务来源
    external_created_at: str = ""    # 外部平台创建时间（原样保留，追溯用）
    external_updated_at: str = ""    # 外部平台更新时间（原样保留，追溯用）

    def to_record(self) -> dict:
        """转为同步引擎记录字典（保持既有 import_tasks 输入兼容）。"""
        return {
            "external_task_id": self.external_task_id,
            "platform": self.platform,
            "title": self.title,
            "wxid": self.wxid,
            "group_name": self.group_name,
            "message": self.message,
            "scheduled_at": self.scheduled_at,
            "status": self.status,
            "source": self.source,
            "created_at": self.external_created_at,
            "updated_at": self.external_updated_at,
        }

def task_display_name(external_task_id, title) -> str:
    """外部任务展示名（TP-016 §9）：API编号_任务标题。

    仅为显示层拼接，不替代外部唯一编号与原始标题（两者都单独保留）。
    无外部编号（手工任务）返回空串，界面回退原显示。"""
    ext = str(external_task_id or "").strip()
    if not ext:
        return ""
    name = str(title or "").strip()
    return f"{ext}_{name}" if name else ext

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
