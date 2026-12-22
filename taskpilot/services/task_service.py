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

    # ---- TP-UI-003：任务控制（暂停/继续/停止，任务书 §3.6） ----
    # 安全边界与 apply_external_status 默认允许集一致：
    # 仅 pending/retry_wait/paused/stopped 可变更；sending/needs_review/终态一律拒绝。
    # 不提供任何快捷重发：继续=恢复待发送调度，重试由调度器既有退避逻辑负责。

    def pause_task(self, task_id: int, reason: str = "用户在工作台暂停任务") -> bool:
        row = self.repo.get(task_id)
        if row is None:
            raise ValueError("任务不存在或已被删除")
        if row["status"] not in ("pending", "retry_wait"):
            raise ValueError(f"当前状态「{row['status']}」不允许暂停：仅待发送/等待重试任务可暂停")
        return self.repo.apply_external_status(task_id, "paused", "local_paused",
                                               reason=reason, source="ui")

    def resume_task(self, task_id: int, reason: str = "用户在工作台继续任务") -> bool:
        row = self.repo.get(task_id)
        if row is None:
            raise ValueError("任务不存在或已被删除")
        if row["status"] not in ("paused", "stopped"):
            raise ValueError(f"当前状态「{row['status']}」不允许继续：仅已暂停/已停止任务可恢复")
        return self.repo.apply_external_status(task_id, "pending", "local_resumed",
                                               reason=reason, source="ui")

    def stop_task(self, task_id: int, reason: str = "用户在工作台停止任务") -> bool:
        row = self.repo.get(task_id)
        if row is None:
            raise ValueError("任务不存在或已被删除")
        if row["status"] not in ("pending", "retry_wait", "paused"):
            raise ValueError(f"当前状态「{row['status']}」不允许停止：仅待发送/等待重试/已暂停任务可停止")
        return self.repo.apply_external_status(task_id, "stopped", "local_stopped",
                                               reason=reason, source="ui")

    def stop_all_tasks(self, reason: str = "用户在工作台停止全部任务") -> dict:
        """停止全部可停止任务（待发送/等待重试/已暂停）。

        作用范围：逐条走 stop_task 同一安全边界；sending/needs_review/终态跳过，
        绝不打断在途发送。返回 {"stopped": [...id], "skipped": [(id, status, 原因)]}。"""
        stopped, skipped = [], []
        for row in self.repo.list_all():
            tid, status = row["id"], row["status"]
            if status in ("pending", "retry_wait", "paused"):
                try:
                    if self.stop_task(tid, reason=reason):
                        stopped.append(tid)
                    else:
                        skipped.append((tid, status, "状态已变化，未停止"))
                except ValueError as exc:
                    skipped.append((tid, status, str(exc)))
            else:
                skipped.append((tid, status, "在途发送/待核验/终态任务不受影响"))
        return {"stopped": stopped, "skipped": skipped}
