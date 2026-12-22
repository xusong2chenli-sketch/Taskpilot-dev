import logging

from ..models import SendResult

logger = logging.getLogger(__name__)

class MockWeComSender:
    """安全模拟发送器：仅返回模拟结果，不控制鼠标键盘，不连接企业微信。

    calls 记录每次 send 调用参数（0.1.4 新增，供测试断言"未调用发送"）。"""
    def __init__(self):
        self.calls: list[tuple] = []

    def send(self, wxid: str, group_name: str, message: str) -> SendResult:
        self.calls.append((wxid, group_name, message))
        if not group_name.strip() or not message.strip():
            # 内容非法属于不可重试错误：重试不会改变结果，直接终态
            return SendResult(False, "群名称或消息内容为空", True, retryable=False)
        return SendResult(True, f"[模拟发送] 账号标识={wxid or '未指定'}；目标群={group_name}；消息长度={len(message)}。未实际发送。", True)

class GuardedSender:
    """发送入口最后一道节点校验（0.1.4 P0-06）。

    包装任意内层发送器：send 前重新读取节点配置并精确匹配任务 wxid，
    未配置/待确认/空 wxid/不一致 → 直接拒绝，绝不触达内层 send()。
    拒绝结果 retryable=False，防止被调度器判为可重试而进入重试循环。
    即使调度器校验之后节点恰好被修改，本守卫仍以发送时刻的最新配置为准。
    """

    def __init__(self, inner, node_service):
        self.inner = inner
        self.node = node_service

    def send(self, wxid: str, group_name: str, message: str) -> SendResult:
        ok, reason = self.node.validate_task_wxid(wxid)
        if not ok:
            logger.error("发送守卫拒绝：wxid=%r，原因=%s", wxid, reason)
            return SendResult(False, f"[发送守卫拒绝] {reason}", True, retryable=False)
        return self.inner.send(wxid, group_name, message)
