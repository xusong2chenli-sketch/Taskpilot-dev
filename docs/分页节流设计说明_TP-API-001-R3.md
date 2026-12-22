# sxjob 分页节流与退避保护设计说明（TP-API-001-R3 §5，P1）

版本：0.1.8-R3 ｜ 分支：feature/TP-API-001-R3-hardening ｜ 基准：1a16933（R2 交付）
实现位置：`taskpilot/adapters/sxjob_api_adapter.py`（SxjobReadonlyClient / SxjobApiAdapter）
专项测试：`tests/test_tp001r3.py`（SxjobThrottleTests / SxjobPaginationGuardTests）

## 1. R2 缺陷

sxjob 分页无页间间隔、429/5xx/超时直接抛错无退避重试、无最大记录数保护、
无 offset 前进/重复页/重复 ID/total 变化校验；单页失败即整批失败但无部分进度
诊断信息。

## 2. 客户端退避重试（SxjobReadonlyClient）

构造参数（可配置，安全默认）：`max_retries=3`、`backoff_base=0.5` 秒、
`backoff_cap=8.0` 秒。

| 错误 | 策略 |
|---|---|
| HTTP 429 | 读 `Retry-After`（秒数形式；HTTP-date/非法→None 回退指数退避）。Retry-After ≤ cap → 等待 min(Retry-After, cap)；**Retry-After > cap → 立即放弃并明确报告**（不长时间挂起，消息含 Retry-After 值与上限） |
| 5xx / 连接与读取超时 / URLError / OSError | 指数退避 `min(base*2^n, cap)` ＋ `random.uniform(0,0.3)` 随机抖动（避免多客户端同步重试风暴） |
| 重试耗尽 | 抛 SyncError（保留原分类 SERVER/NETWORK），消息含"已重试 N 次仍失败，放弃本次请求" |
| 401/403/422＋90006/业务码 90002/90006 | AUTH，**不重试** |
| 坏 JSON/结构非法 | FORMAT，**不重试** |
| 其他 4xx/未知业务码 | SERVER，**不重试**（重试无意义且浪费平台配额） |

限流/重试状态为**实例私有**（无共享全局）——hnwb/sxjob 两平台完全隔离；
hnwb 客户端保持 R2 行为（任务书 §5 范围仅 sxjob；hnwb 列表已有页间
list_interval 节流，重试策略留待后续任务，文档明示）。

## 3. 适配器分页保护（SxjobApiAdapter.fetch_tasks）

构造参数：`request_interval=0.2` 秒（页间节流，可配置，测试可置 0）、
`max_records=20000`（单次拉取记录数保护）、`max_retries/backoff_base/backoff_cap`
透传客户端。

| 校验 | 行为 |
|---|---|
| 页间节流 | 每页之间 sleep(request_interval)（最后一页后不等待） |
| offset 回显 | 响应 data.offset ≠ 请求 offset → FORMAT"offset 未前进"，终止不标成功（回显缺失时跳过该项） |
| 重复页 | 相邻满页的**完整 ID 序列**一致 → FORMAT"重复页"终止。仅首条相同不判重复页（跨页个别重复 ID 走去重，避免误杀合法数据）——专项测试分别覆盖整页重复与跨页重复两条路径 |
| 重复 ID | 跨页去重跳过＋计数告警（不重复入库） |
| total 变化 | 记录告警不中断，以最新 total 为准 |
| 空页/条数不足/offset≥total | 正常终止；MAX_PAGES=1000 死循环保护 |
| max_records 超限 | FORMAT"保护上限"明确报错（不静默截断冒充全量） |
| 单页失败（重试耗尽） | 抛 SyncError 附部分进度诊断："已完成 N 页、获取 M 条，offset=X…本批不标记成功"；**绝不返回部分列表冒充全量成功** |

部分进度后的安全重试：SyncService 整批失败路径不入库（failed=1），下轮同步
全量重拉＋引擎 dedup_key（sxjob:id 前缀）去重＝安全重试，无需增量游标
（supports_incremental=False 不变，平台无增量过滤证据）。

## 4. 测试覆盖（本地桩，虚构故障注入，仅 GET）

退避：429 两次后成功（请求数=3）/Retry-After≈1 秒被尊重（耗时≥0.9s）/
Retry-After=30>cap 立即放弃（请求数=1）/5xx 退避后成功/超时重试后成功/
耗尽计数与请求数（1+2）/AUTH 不重试/FORMAT 不重试/重试错误消息不含 Key。
分页：正常多页（2+2+1）/间隔可配（耗时断言）/offset 回显异常/整页序列重复/
跨页重复 ID 去重/total 变化继续/空列表单次请求/max_records 超限/
中途失败部分进度诊断（"已完成 2 页、获取 4 条…不标记成功"）/两平台限流隔离
（sxjob 重试状态不影响 hnwb 客户端实例）。

旧测试三处夹具最小调整（基类客户端 max_retries=0 保留"单次故障→错误分类"
断言语义等）见 `docs/测试豁免记录_TP-API-001-R3.md`。

## 5. 已知限制

- 真实 sxjob 429/Retry-After 行为未实测（第一阶段取证未触发限流）；退避策略
  按 HTTP 标准语义实现，桩测试验证逻辑，不冒充真实限流验证。
- hnwb 侧重试策略不在本任务范围（§5 明确 sxjob），保持 R2 行为＋页间节流。