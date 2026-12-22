# 数据库兼容说明（TP-API-001，0.1.8）

## 一、本轮零数据库迁移

- **SCHEMA_VERSION 保持 6**，无任何 DDL（不新增表/列/索引，不改不删）。
- 新增配置全部存既有 `app_settings` 键 `api_config` 的 JSON 内（运行时 setdefault 兜底 + migrations.API_CONFIG_DEFAULT 补播默认值，幂等）：
  - `api_mode`："mock"（默认）/"real"（未适配，禁止启用）
  - `incremental_cursor`：上次成功同步的最大外部 updated_at（原始带时区字符串；初始 null；清空配置时重置 null）
- 同步统计新增 `updated` 键：存 `api_config.last_sync_result` JSON（十键），旧九键/四键读取路径全部兼容。
- 旧库（v6）直接打开即用；v0~v5 旧库仍按既有链路逐级自动迁移到 v6（只增不改不删，历史任务/发送日志/执行记录/核验记录/租约零丢失），本轮未触碰迁移逻辑。
- 重复打开数据库不重复迁移（既有幂等框架）；升级前备份方案见《数据库迁移与状态机说明》第七章。

## 二、模拟平台数据库与业务库分离

- 模拟平台自有 SQLite：`mock_platform/data_store.py`，表 `mock_tasks`（10 列，含 deleted 软删标记），文件由 `--db` 指定（默认 mock_platform_data.sqlite3；测试用 :memory:）。
- **该库不属于 TaskPilot 业务库**，不参与业务库迁移；TaskPilot 不直接读取它，只经 HTTP API 获取数据（核心验收原则）。
- :memory: 模式共享连接 + RLock；文件模式每次短连接（独立于业务库连接池）。

## 三、兼容性测试证据

- 旧 337 项测试零删除/跳过/放宽（唯一书面豁免：test_ui_framework:355 窗口标题版本断言 0.1.7→0.1.8，见测试报告第三节）。
- 新增 57 项含：SQLite 持久化（重开 Database 后任务仍在）、多次同步一致性（游标推进/整批失败保留旧游标）、清空配置清游标、旧 MockTaskAdapter 路径行为不变（无 updated_at 的旧记录不触发内容更新）。
- 全量 **394 项 OK（148.538s）**，原始日志 docs/测试日志_TP-API-001.md。
