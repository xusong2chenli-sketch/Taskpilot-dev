"""模拟平台 API Key 鉴权（TP-API-001，模拟专用）。

鉴权方式为 TaskPilot 模拟服务自定义：请求头 X-API-Key 精确匹配。
真实平台鉴权方式（Header 名/签名/Token 换取）待正式 OpenAPI 文档确定，
不得把本实现当作真实平台鉴权。Key 只保存在内存，不落盘、不写日志。
"""
import hmac
import secrets


def generate_demo_key() -> str:
    """生成虚构演示 Key（随机、仅内存/控制台展示，不是真实凭据）。"""
    return "tp-demo-" + secrets.token_hex(16)


class ApiKeyAuth:
    """常量时间比较，防时序侧信道；Key 原文不出现在任何错误信息/日志中。"""

    HEADER = "X-API-Key"

    def __init__(self, api_key: str):
        self._key = str(api_key or "")

    def check(self, provided) -> bool:
        if not self._key:
            return False  # 服务未配置 Key 时一律拒绝（不允许无鉴权访问）
        return hmac.compare_digest(str(provided or ""), self._key)