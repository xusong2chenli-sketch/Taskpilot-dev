"""外部平台适配器包（TP-API-001，0.1.8）。

- mock_api_adapter：通过真实 HTTP 请求访问 TaskPilot 本地模拟平台
  （mock_platform 包独立服务），simulated=True，不是真实业务平台。
- real_api_adapter：真实平台适配器占位——正式 OpenAPI 文档未提供，
  未适配前禁止启用，fetch_tasks 抛 NotImplementedError。

数据流程：模拟平台 SQLite → HTTP API → 适配器（字段映射/时区转换）
→ ExternalTask 标准对象 → SyncService → TaskPilot SQLite → UI。
TaskPilot 禁止直接读取模拟平台内部存储。
"""