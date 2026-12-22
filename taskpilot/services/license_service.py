class LicenseService:
    """授权占位接口。未连接授权服务器，不提供真实授权保护。"""
    OFFLINE_GRACE_DAYS = 7
    def status(self):
        return {"licensed": False, "mode": "placeholder", "message": "授权服务尚未配置"}
    def activate(self, activation_code: str):
        raise NotImplementedError("一机一码激活服务器尚未开发")
    def validate_offline(self):
        raise NotImplementedError("离线 7 天校验尚未开发")
