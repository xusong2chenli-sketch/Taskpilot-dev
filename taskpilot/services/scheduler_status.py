"""调度引擎运行状态查询服务（TP-ENG-001-R1 §3.3）。

为 UI 工作台和日志提供调度器实时运行状态快照，包括：
- 调度器暂停/运行状态
- 各状态任务计数
- 最近一次调度执行时间和错误信息

只读服务，不修改任何任务或数据库状态。
"""
import logging
from ..repository import TaskRepository

logger = logging.getLogger(__name__)

# TP-ENG-001-R1 完整状态枚举（v7 迁移扩展）
TASK_STATUSES = (
    "pending",       # 待执行
    "sending",       # 执行中（已认领）
    "retry_wait",    # 等待重试
    "simulated",     # 模拟成功（终态）
    "failed",        # 确认失败（终态）
    "cancelled",     # 已取消（终态）
    "intercepted",   # 已拦截（终态）
    "needs_review",  # 结果不确定，等待人工核验（终态）
    "paused",        # 已暂停（外部状态映射）
    "stopped",       # 已停止（外部状态映射）
)


class SchedulerStatusService:
    """调度引擎运行状态查询。

    构造时注入 TaskScheduler 实例和 TaskRepository，提供 get_status() 快照方法。
    """

    def __init__(self, scheduler, repo: TaskRepository):
        self.scheduler = scheduler
        self.repo = repo

    def get_status(self) -> dict:
        """返回调度引擎运行状态快照。

        各字段含义：
        - is_paused: 调度器是否暂停
        - pending_count: 待执行任务数
        - sending_count: 执行中任务数
        - retry_wait_count: 等待重试任务数
        - simulated_count: 模拟成功任务数
        - failed_count: 确认失败任务数
        - cancelled_count: 已取消任务数
        - intercepted_count: 已拦截任务数
        - needs_review_count: 等待人工核验任务数
        - last_run_at: 最近一次调度执行时间（None=从未执行）
        - last_error: 最近一次调度错误（None=无错误）
        """
        return {
            "is_paused": self.scheduler.is_paused(),
            "pending_count": self.repo.count_by_status("pending"),
            "sending_count": self.repo.count_by_status("sending"),
            "retry_wait_count": self.repo.count_by_status("retry_wait"),
            "simulated_count": self.repo.count_by_status("simulated"),
            "failed_count": self.repo.count_by_status("failed"),
            "cancelled_count": self.repo.count_by_status("cancelled"),
            "intercepted_count": self.repo.count_by_status("intercepted"),
            "needs_review_count": self.repo.count_by_status("needs_review"),
            "last_run_at": getattr(self.scheduler, "last_run_at", None),
            "last_error": getattr(self.scheduler, "last_error", None),
        }
