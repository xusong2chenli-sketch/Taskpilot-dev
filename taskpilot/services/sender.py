import logging
from abc import ABC, abstractmethod

from ..models import SendResult

logger = logging.getLogger(__name__)

class IdempotentSenderAdapter(ABC):
    """真实发送适配器幂等接口（0.1.5 设计，本轮不实现真实发送）。

    接入真实企业微信/外部平台时，适配器必须实现本接口：
    - idempotency_key 由调度器统一生成（external_task_id#attempt），
      同一 key 的重复调用不得产生第二次实际发送；
    - 适配器须先向平台查询该 key 的既有发送结果（平台侧幂等确认），
      已存在成功记录 → 直接返回成功，不再发送；
    - 平台无法确认结果（超时/断连/崩溃后状态未知）→ 返回
      SendResult(success=False, detail=..., retryable=False) 并由调度层
      转 needs_review 人工核验，绝不盲目重发。

    边界声明：鼠标键盘模拟发送无法向平台做幂等确认，不能声称端到端
    exactly-once；本地执行记录/租约只是幂等保护基础，真实发送结果
    不确定时仍需人工核验（任务书 P0 要求）。
    """

    @abstractmethod
    def send_with_key(self, idempotency_key: str, wxid: str,
                      group_name: str, message: str) -> SendResult:
        """以幂等键发送：同键重复调用不重复发送；结果不确定时明确标注。"""
        raise NotImplementedError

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


class RoutingSender:
    """按运行时「真实发送」开关路由：模拟（默认）或真实（UI 自动化键鼠）。

    - 开关每次 send 时读取，保存后立即生效，无需重启；
    - 真实发送前必须经群映射把外部平台原始群名解析为本机企业微信实际群名，
      未映射一律拒绝（不猜测、不广播、不回落模拟）；
    - 真实发送器抛出的异常（提交后结果不确定）原样上抛，由调度层转
      needs_review 人工核验，绝不自动重发。
    """

    def __init__(self, mock, real, settings, group_resolver=None):
        self.mock = mock
        self.real = real
        self.settings = settings
        self.group_resolver = group_resolver

    def send(self, wxid: str, group_name: str, message: str) -> SendResult:
        if not self.settings.get_real_send():
            return self.mock.send(wxid, group_name, message)
        actual = group_name
        if self.group_resolver is not None:
            mapped, status = self.group_resolver(group_name)
            if status != "mapped" or not str(mapped or "").strip():
                return SendResult(
                    False,
                    f"[真实发送拒绝] 群「{group_name}」未建立到实际企业微信群的映射，"
                    "禁止发送（请先在「群配置管理」完成映射并人工确认群名）",
                    simulated=False, retryable=False)
            actual = str(mapped).strip()
        return self.real.send(wxid, actual, message)
