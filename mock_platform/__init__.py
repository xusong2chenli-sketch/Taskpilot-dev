"""TaskPilot 本地模拟外部平台（TP-API-001，0.1.8）。

**模拟专用**：本包是 TaskPilot 自建的本地模拟 HTTP API 服务，用于按真实
HTTP 调用方式验证任务拉取/增量同步/状态变化/异常处理链路。它不是
hnwb.net 或任何真实业务平台的接口实现——真实接口路径、字段、鉴权方式
必须等项目方提供正式 OpenAPI 文档后另行适配（taskpilot/adapters/real_api_adapter.py）。

独立性约定：
- 只依赖 Python 标准库（http.server/sqlite3/json），不 import taskpilot；
- 自带独立 SQLite 存储，不读写 TaskPilot 数据库；
- TaskPilot 只能通过 HTTP 请求访问本服务，禁止直接读取内部存储。

启动：python -m mock_platform --port 8765 --db 路径 --key 演示Key
（Key 缺省时随机生成并打印到控制台；演示 Key 为虚构值，不是真实凭据。）
"""

__all__ = ["server", "auth", "task_service", "data_store"]