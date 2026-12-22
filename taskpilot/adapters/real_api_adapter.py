"""真实平台适配器占位（TP-API-001，0.1.8）。

**未适配，禁止启用。** 用户提供的 hnwb.net OpenAPI 文档地址经核查不可
获取（站点为招聘门户首页，/openapi.json 被兜底路由重定向回首页，无 JSON
文档；详见交付报告）。按任务书 §2/§10：不得猜测真实接口路径、请求字段、
响应字段、鉴权方式、分页与增量规则、状态值。

待项目方提供 openapi.json 后，在本适配器内实现：
- 鉴权方式（Header 名/签名/Token）；
- 任务列表/详情/状态接口路径与请求参数；
- 真实字段 → ExternalTask 标准对象映射层（UI/调度器/数据库不跟随外部字段）；
- 分页规则与增量同步规则；
- 真实状态值 → 标准外部状态映射；
- 错误响应 → SyncError 分类。
"""
from ..services.sync_service import TaskSourceAdapter, SyncError, SyncErrorKind


class RealApiAdapter(TaskSourceAdapter):
    """真实业务平台适配器占位：正式 API 文档未提供，未完成适配。"""

    name = "real"
    simulated = False
    supports_incremental = False

    def __init__(self, base_url: str = "", api_key: str = ""):
        self.base_url = str(base_url or "").rstrip("/")
        self._api_key = str(api_key or "")

    def fetch_tasks(self, updated_since=None) -> list[dict]:
        raise NotImplementedError(
            "真实平台接口尚未适配：hnwb.net OpenAPI 文档不可获取，"
            "请提供 openapi.json 文件（接口路径/鉴权/字段/分页/增量/状态值/错误码）。"
            "在此之前禁止发起真实 API 请求；开发测试请使用本地模拟平台。")