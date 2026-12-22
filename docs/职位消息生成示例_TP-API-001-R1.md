# 职位消息生成示例（TP-API-001-R1 / 0.1.8-R1）

日期：2026-12-22

**数据来源声明：以下示例全部由本地桩服务（127.0.0.1 随机端口）与虚构脱敏数据生成，不是真实平台响应。** 真实平台消息示例待 OpenAPI JSON＋只读 Key 到位后取证补充。示例用于展示模板渲染、多职位拼接、缺失标注与错误拒绝行为，均已由 tests/test_real_api_tp001r1.py 专项断言。

## 1. 默认模板（可配置，存 app_settings 键 job_message_template）

```
【职位招聘】

职位名称：{name}
薪资待遇：{salary}
工作地点：{location}

职位介绍：{description}

查看职位详情：
{url}
```

允许占位符：`{name} {salary} {location} {description} {url} {job_id}`。未知占位符/空模板拒绝保存（ValueError，UI 提示"模板校验失败"）。配置入口：平台数据同步页 →"职位消息模板…"（保存/恢复默认/取消）。

## 2. 单职位示例（桩数据，虚构）

输入：任务详情含 job_ids=["2286"]；/job/info 返回 name="示例职位A"、salary="6000-8000元/月"、location="合肥"、description="示例职位描述（虚构）"。

输出消息：

```
【职位招聘】

职位名称：示例职位A
薪资待遇：6000-8000元/月
工作地点：合肥

职位介绍：示例职位描述（虚构）

查看职位详情：
https://www.hnwb.net/job/2286
```

返回结构：`{ok:True, message:…, job_ids:["2286"], errors:[], simulated:False, jobs:[JobInfo…], detail_urls:{"2286":"https://www.hnwb.net/job/2286"}}`——**职位信息（jobs）与详情链接（detail_urls）分别保存**。

## 3. 多职位示例（明确支持，不静默丢失）

job_ids=["2286","3301"] → 逐职位按模板生成后以分隔线拼接：

```
【职位招聘】
…（职位A全文，链接 /job/2286）

————————————

【职位招聘】
…（职位B全文，链接 /job/3301）
```

顺序与 job_ids 一致（专项测试逐段断言 ID↔内容对应）。任一职位获取/链接失败 → 整体 ok=False、message 为空、errors 逐条记录（明确拒绝，不产出残缺消息）。

## 4. 字段缺失示例（不虚构内容）

salary 为空 → 消息中该行渲染为 `薪资待遇：（未提供）`；missing_fields() 返回 ["salary"] 供调用方记录。

## 5. 失败示例（明确记录错误）

| 场景 | 行为 |
|---|---|
| 详情未发现职位 ID | ok=False，errors=["未发现职位 ID…"]，不调用 /job/info |
| messages 非法 JSON | errors 记录"不是合法 JSON 字符串"，不猜测 |
| 职位不存在（业务码非0） | errors=["职位 9999… 获取失败（server）"]，整体拒绝 |
| /job/info 网络失败 | errors 含 network 分类，整体拒绝；已获取 jobs 保留追溯 |
| 缺职位 ID 的 JobInfo | build_single 抛 JobMessageError"职位 ID 缺失" |

## 6. 模拟与真实统一对象

模拟源生成 JobInfo 时 `simulated=True`＋source_detail 标注"模拟"；真实源恒 False。消息结果 dict 的 simulated＝所有职位均为模拟才 True（双层标注，模拟内容绝不冒充真实）。UI 预览对话框标题明示"只读生成，真实发送仍禁用"。

## 7. 发送边界

本阶段**只生成文本，不发送**。真实企微发送仍禁用（TP-015 发送安全验收未通过，不宣称 exactly-once）；模拟发送成功一律标注"成功（模拟）"。