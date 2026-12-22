# 新增功能说明与启动操作（TP-API-001，0.1.8）

## 一、已实现功能清单（本轮）

1. **独立模拟平台 HTTP 服务**（mock_platform/，仅标准库）：API Key 鉴权（X-API-Key）、JSON 请求响应、参数校验、统一错误响应、分页（page/page_size）、增量（updated_since 严格大于）、任务详情/新增/修改/暂停/恢复/停止/取消/软删除、健康检查、11 种故障注入（次数限定）、fixtures 重置；可命令行独立运行，不依赖 TaskPilot。
2. **真实 HTTP 适配器**（HttpMockApiAdapter）：urllib 真实请求；分页聚合；增量游标；错误映射 AUTH/SERVER/NETWORK/FORMAT；ISO 时区→本地 naive；ExternalTask 十字段统一转换；单条坏记录不丢批。
3. **真实适配器占位**（RealApiAdapter）：fetch_tasks 抛 NotImplementedError；UI 真实模式禁用；set_api_mode("real") 拒绝。**未猜测任何真实接口。**
4. **同步引擎增强**：增量游标持久化（拉取成功即推进，单条坏数据不阻塞；整批失败或节点阻断保留旧游标）；任务变更检测（updated_at 推进+内容差异→白名单更新，sending/needs_review/终态保护）；wxid 变更不更新归属（不匹配置 paused）；统计新增"变更（updated）"键；旧 MockTaskAdapter 路径行为不变。
5. **API 配置页**：API 模式下拉（模拟平台可选/真实平台禁用+说明）；模拟模式常驻醒目横幅"当前连接的是 TaskPilot 本地模拟平台，不是真实业务平台"；测试连接分流（模拟模式+配置齐→真实 HTTP /health 探测，文案不含"连接成功"）；统计行加"变更 X"；Key 掩码/明文警示原样保留。
6. **装配与重建**：MainWindow 按配置自动选择 HTTP 适配器；保存配置后签名变化即重建（后台线程不重建，SyncWorker 持 sync 引用）。
7. **零数据库迁移**：api_mode/incremental_cursor 存 api_config JSON；SCHEMA_VERSION 保持 6。
8. **测试**：专项 57 项（真实 HTTP）+ 全量 394 项 OK + windows 冒烟 13 张截图。

## 二、启动与操作说明

### 1. 环境准备
```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

### 2. 单独启动模拟外部平台（窗口 A）
```powershell
python -m mock_platform --port 8765
# 启动后控制台打印演示 API Key（tp-demo- 前缀，虚构）；记下该 Key
# 可选：--db 数据文件路径（默认 mock_platform_data.sqlite3）、--key 自定义演示Key、--no-fixtures
```

### 3. 启动 TaskPilot（窗口 B）
```powershell
python main.py
```

### 4. 界面操作流程
1. **节点设置**：配置本机唯一节点 wxid 为 `wxid_demo_node`（演示数据节点；真实使用填自己的 wxid，但演示任务将因不匹配被拒绝——这是单节点规则的正确行为）。
2. **平台数据同步**：API 模式选"模拟平台"；API 地址填 `http://127.0.0.1:8765`；API Key 填窗口 A 打印的演示 Key；保存配置。
3. **测试连接**：提示"模拟平台可达……不是真实业务平台；真实接口未接入"（真实 HTTP /health）。
4. **立即拉取（手动同步）**：获取 26 / 新增 21 / wxid 不匹配 1 / wxid 为空 2 / 格式错误 1 / 失败 1；任务管理页可见"MOCK-API-001_每日业务通知"等。
5. **自动同步**：开启后默认 30 秒间隔（5~3600 可调）经 HTTP 增量拉取。
6. **模拟状态变化**（窗口 A 或任意 HTTP 工具，带 X-API-Key 头）：
   `POST http://127.0.0.1:8765/api/v1/tasks/MOCK-API-001/pause` → 下轮同步后本地变 paused，不再启动新发送。
7. **模拟异常**：`POST /api/v1/admin/fault`，body `{"type":"server_error","times":1}` → 下轮同步报错（本地任务保留），次数用完自动恢复。
8. 关闭 TaskPilot 再打开：任务、配置、游标全部保留（SQLite 持久化）。

### 5. 测试命令
```powershell
python -m compileall -q taskpilot tests mock_platform main.py
python -X utf8 -m unittest tests.test_mock_platform_api -v   # 57 项（GUI 用例需 PySide6；offscreen 可设 QT_QPA_PLATFORM=offscreen）
python -X utf8 -m unittest discover -s tests -v              # 全量 394 项
```

## 三、模拟功能与真实功能对照表

| 能力 | 本轮状态 | 说明 |
|---|---|---|
| 外部平台任务拉取 | **模拟环境验证（真实 HTTP）** | 本地模拟平台，非 hnwb.net；通信为真实 HTTP 请求 |
| 增量/分页/状态/异常 | 模拟环境验证 | 模拟约定，真实规则待 openapi.json |
| 真实平台 API 对接 | **尚未实现** | RealApiAdapter 占位；文档不可获取，不猜测 |
| 企业微信发送 | 模拟（MockWeComSender） | 不操作真实企微 |
| 推送回填/小程序跳转/企微飞书通知 | 尚未实现 | TP-CALLBACK-001/TP-MINI-001/TP-NOTIFY-001 后续 |
| 授权服务器/离线7天/防回拨/EXE/多wxid | 尚未实现 | 按既定计划 |
| API Key 加密存储 | **尚未实现（明文保存）** | 问题保留清单，未标记已解决 |
| 端到端 exactly-once | 尚未实现 | 本地幂等基础+needs_review 兜底 |
