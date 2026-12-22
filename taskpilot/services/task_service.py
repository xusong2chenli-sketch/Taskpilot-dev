from ..models import Task
from ..repository import TaskRepository
from .node_service import NodeService

class TaskService:
    def __init__(self, repo: TaskRepository, node_service=None):
        self.repo = repo
        # 0.1.4 P0-04：入库服务层节点校验，防止任何调用入口绕过同步过滤
        self.node = node_service or NodeService(repo.db)
    def add(self, task: Task):
        if not task.group_name.strip(): raise ValueError("群名称不能为空")
        if not task.message.strip(): raise ValueError("消息内容不能为空")
        if not task.scheduled_at.strip(): raise ValueError("计划发送时间不能为空")
        ok, reason = self.node.validate_task_wxid(task.wxid)
        if not ok: raise ValueError(reason)
        new_id = self.repo.create(task)
        if new_id is None: raise ValueError(f"外部任务 ID 已存在：{task.external_task_id}")
        return new_id
    def update(self, task: Task):
        if not task.id: raise ValueError("任务 ID 缺失")
        if not task.group_name.strip() or not task.message.strip(): raise ValueError("群名称和消息内容不能为空")
        # sending 保护检查在前（0.1.3 规则与文案保留）
        row = self.repo.get(task.id)
        if row is not None and row["status"] == "sending":
            raise ValueError("任务正在执行中（发送中），禁止编辑；请等待执行完成后再试")
        # 0.1.4 P0-04：写入前节点 wxid 校验，不匹配值绝不落库（T17 防绕过）
        ok, reason = self.node.validate_task_wxid(task.wxid)
        if not ok:
            raise ValueError(reason)
        if not self.repo.update(task):
            raise ValueError("任务正在执行中（发送中），禁止编辑；请等待执行完成后再试")
    def delete(self, task_id: int):
        if not self.repo.delete(task_id):
            raise ValueError("任务正在执行中（发送中）禁止删除，或任务已被删除")
    def search(self, status=None, group_keyword="", wxid_keyword="", external_keyword=""):
        """状态筛选 + 群名称/wxid 模糊搜索（0.1.2 界面用，只读）。
        0.1.6：external_keyword 按外部任务 ID/标题模糊查询（TP-016 §9）。"""
        return self.repo.search_tasks(status=status or None,
                                      group_keyword=(group_keyword or "").strip(),
                                      wxid_keyword=(wxid_keyword or "").strip(),
                                      external_keyword=(external_keyword or "").strip())
