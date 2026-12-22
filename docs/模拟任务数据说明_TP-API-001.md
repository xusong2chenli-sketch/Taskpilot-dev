# 模拟任务数据说明（TP-API-001，0.1.8）

> 全部数据为**虚构**：虚构任务、虚构账号（wxid_demo_node / wxid_other_node）、虚构群名与消息内容。**不含任何真实 API Key、账号密码**；测试 Key 为虚构演示值（tp-test-demo-key-001 / tp-demo- 前缀自动生成），不是真实凭据。

## 一、数据位置与载入

- 文件：`mock_platform/fixtures/tasks.json`（26 条，MOCK-API-001 ~ MOCK-API-026）。
- 服务启动默认载入；`POST /api/v1/admin/reset`（模拟专用）恢复初始数据；`--no-fixtures` 空库启动。
- 载入时 created_at/updated_at 经 `canonical_iso` 规范化为 `+0800` 格式。

## 二、任务书 §3.2 十三类场景覆盖对照

| 场景 | 任务 | 说明 |
|---|---|---|
| 正常待发送 | MOCK-API-001 | pending，wxid_demo_node 匹配 |
| 定时发送 | MOCK-API-002 | scheduled_at=2099-06-01T10:30:00+08:00（未来） |
| 已暂停 | MOCK-API-003 | status=paused |
| 已停止 | MOCK-API-004 | status=stopped |
| 已取消 | MOCK-API-005 | status=cancelled |
| 已完成 | MOCK-API-006 | status=completed（updated_at=2026-12-21T09:05:00） |
| wxid 匹配 | 001~006、010~026 | wxid_demo_node（演示节点） |
| wxid 不匹配 | MOCK-API-007 | wxid_other_node → 拒绝导入 |
| wxid 为空 | MOCK-API-008（空串）/ 009（NULL） | 拒绝导入 |
| 缺少必要字段 | MOCK-API-010 | message 空 → skipped_format |
| 时间非法 | MOCK-API-011 | scheduled_at="not-a-datetime" → failed 记原因 |
| 重复任务 | 任意 ID 重复 POST → 409；重复同步 → 去重 | external_task_id UNIQUE |
| 已修改任务 | MOCK-API-002 | updated_at(09:15) > created_at(08:05)，消息内容曾变更；PUT 修改后 updated_at 推进 |
| 多页数据 | 26 条 / page_size=10 → 3 页 | 页1排序前10：006,001,003,004,005,007,008,009,010,011 |

012~026 为分页填充任务（pending、wxid_demo_node、虚构群名/消息、未来计划时间）。

## 三、全量同步预期统计（节点配置 wxid_demo_node 时）

- fetched=26；inserted=21；wxid_mismatch=1（007）；wxid_empty=2（008/009）；format_error=1（010）；failed=1（011）；duplicate=0。
- 再次全量同步：inserted=0、duplicate_skipped=21，updated 视外部变更而定（幂等）。
- missing_field 故障（剔页1首条 006 的 wxid）：该条转 wxid_empty/format 拒绝，其余照常（不丢整批）。
- incomplete_page 故障（首页截断剩1条）：fetched=17（1+10+6 按实际截断口径，测试以实际返回断言）。

## 四、动态场景（测试/冒烟中经 HTTP 触发）

- 新增：POST /api/v1/tasks（201；重复 409）→ 增量同步可见（新建 updated_at=now > 游标）。
- 修改：PUT（消息/时间变更，updated_at 推进）→ 同步后本地内容更新（updated 计数）。
- 状态：pause/resume/stop/cancel → 本地状态映射落库（sending 保护路径见字段映射说明）。
- 软删除：DELETE → 列表不再返回；本地已导入任务不受影响（真实删除语义待文档）。
- 故障注入：11 种（见 API 接口说明第六节），次数限定自动复位。

## 五、纪律

- 模拟数据不得用于宣称真实平台已接入；界面与日志全部标注"模拟"。
- 真实 API Key 只能通过安全配置方式提供，禁止写入源码、测试数据、Git、截图、日志（本轮 Key 均为虚构演示值；API Key 明文存储问题仍在已知问题清单，未解决）。
