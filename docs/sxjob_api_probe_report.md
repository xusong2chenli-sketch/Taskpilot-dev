# sxjob.net 真实 API 只读取证报告（TP-API-001-R2 第一阶段）

- 取证日期：2026-12-22（Asia/Shanghai，UTC+8）
- 取证方式：真实平台只读 GET，最小样本、低频（请求间隔 ≥1.2 秒）、超时 20 秒
- 鉴权：请求头 `X-Api-Key`（密钥仅存于本机临时凭据文件，未写入任何仓库文件、日志、报告、截图）
- 原始脱敏报文：`docs/evidence_TP-API-001-R2/sxjob_0*.json`（含请求时间、HTTP 状态码、耗时、响应体）
- 安全声明：全程未执行任何 POST/PUT/PATCH/DELETE；未创建、修改、删除、回填或触发推送。密钥此前在聊天中暴露过，**建议轮换**。

## 一、探测记录汇总

| # | 请求（GET） | 时间（CST） | HTTP | 业务码 | 耗时 | 结论 |
|---|---|---|---|---|---|---|
| 1 | `/openapi/openapi.json` | 22:41:42 | 200 | —（文档非业务包裹） | 0.235s | 文档端点确认，与此前保存副本一致 |
| 2 | `/openapi/job/list?limit=2&offset=0` | 22:41:43 | 200 | 200 | 0.138s | 列表结构确认，total=1143 |
| 3 | `/openapi/job/list?limit=1&offset=1142` | 22:41:45 | 200 | 200 | 0.256s | 末页边界确认：返回 id=3（最后一条） |
| 4 | `/openapi/job/list?limit=1&offset=0&order=-id` | 22:41:46 | 200 | 200 | 0.209s | order 参数被接受，与默认排序一致 |

所有请求直连可达（无需代理）。

## 二、已验证结论（证据等级：真实响应）

1. **OpenAPI 文档端点**：`GET https://www.sxjob.net/openapi/openapi.json`（需 Key 头）。openapi 3.0.0，标题「节点人才 OpenAPI」v1.0.0。**当前 Key 可见的 paths 仅 `/job/list` 一个接口**。
2. **鉴权**：请求头 `X-Api-Key`；文档明确密钥不放 URL。业务包裹为 `{ code, data }`（文档 x-result-pick 说明确认），成功 `code=200`。
3. **`/job/list` 为职位列表接口，不是任务同步接口**。返回 `{ code:200, data:{ limit, offset, order, total, list:[职位对象…] } }`。
4. **分页已真实验证**：`limit`/`offset` 生效（limit=2 返回 2 条；offset=1142&limit=1 返回末条 id=3）；`total=1143` 与实际数据一致；响应回显 `order:["-id"]`，默认按 id 降序。`order=-id` 参数被接受且结果一致；其他 order 值未测试。
5. **时间格式**：ISO8601 UTC 带 `Z`（如 `2026-12-22T14:27:44.000Z`）。本地调度需转 Asia/Shanghai（+8h）。
6. **状态字段**（实测样例取值）：
   - `is_validated`：0/1（文档：0-待审核 1-已通过）
   - `expired_status_code`：实测=1，`expired_status`="招聘中"；其余枚举值未取证
   - `deleted_at`：null 表示未删除（软删除标记）
7. **薪资**：`salary_low`/`salary_high` 为**字符串**小数（"3000.00"）；`salary_model`="month"；`salary_display` 为现成展示串（"3000-4000元/月"）；`salaryModel`="月结"。
8. **职位详情链接**：每条职位自带真实短链 `job_detail_url`（如 `https://www.sxjob.net/s/kv9`），无需拼接。小程序码图 `wxa_qr_url`/`minicode.url` 为 OSS 图片地址（未验证扫码行为）。
9. **平台侧脱敏**：文档声明 password/salt/identity_card/real_name/deviceid/各平台 openid 等任何 Key 均不返回；mask_phone 开关控制手机号掩码。本次样例中 `contact_mobile` 已由取证脚本本地脱敏。
10. **筛选参数**（文档定义，本轮未逐个实测）：company_id、subarea_id、category_id、is_validated、keyword、salary_low、salary_high、edu、region、work_years、created_start、created_end（时间格式 YYYY-MM-DD HH:mm:ss）。

## 三、字段清单（list 项，实测两条样例并集）

业务核心字段：`id, company_id, company_name, title, work_type, work_type_value, subarea_id, category_id, region, salary_low, salary_high, salary_face, salary_model, salary_unit, salary_display, salaryModel, edu, edu_value, work_years, work_years_value, fresh_graduate, peoples, welfare, content, address, address_id, is_validated, expired_at, expired_status, expired_status_code, created_at, updated_at, info_updated_at, modified_at, edited_at, deleted_at, job_detail_url, wxa_qr_url, minicode, show_platform, labels, newly`

统计/运营字段：`views, virtual_views, applies, call, im, collect_num, interview_num, views_today, applys_today, calls_today, refresh_cron, is_refresh_cron, refresh_deadline, refresh_start_time, refresh_end_time, republish_at, is_recommend, reduce_weight, is_privacy, resume_integrity`

联系人字段（敏感，入库前必须脱敏/剔除）：`contact_name, contact_email, contact_mobile, contact_phone, qq, ip`

其余平台内部字段：`user_id, child_user_id, is_service, info_type, site_id, trading_area_id, gender, age_low, age_high, department, attachment, admin_id, cash_back, validated_reason, offline_reason, removed_reason, alipay_job_id, del_operator, remark, discrimination_reson, manager_publish_id, manager_edit_id, is_huai_hua_async, repeal_auth_at, huai_hua_async_res, feed_id, odd_huai_hua_async, minicode_img`

字段类型注意：`salary_low/high` 字符串；`minicode_img` 可为 null 或整数（13710）；`welfare` 为逗号包裹 ID 串（",29,25,"）；`show_platform` 逗号分隔数字串；`labels` 实测均 null（结构未知）。

## 四、未验证 / 未实现（明确标注，不得宣称已接入）

| 项 | 状态 | 说明 |
|---|---|---|
| 任务接口（wxb-task 类） | **未发现** | 当前 Key 的 OpenAPI 仅含 /job/list；不得复用 hnwb endpoint |
| 群列表/群标签接口 | **未发现** | 同上 |
| 职位详情 API（/job/info 类） | **未发现** | 列表项已含 content 全文与 job_detail_url，是否需要详情接口待平台方确认 |
| 错误码全集 | 部分 | 本轮全部 200；此前会话曾实测无权访问返回 HTTP 422＋code=90006（"该密钥无权访问此接口"）⚠️单源待校验（本轮未复现） |
| order 其他取值 / limit 上限 | 未验证 | 仅验证 -id 与默认一致 |
| expired_status_code 其余枚举 | 未验证 | 仅见 1=招聘中 |
| 短链浏览器可达性 | 未验证 | job_detail_url 由平台返回，未做打开验证（避免额外请求） |
| 时区语义 | 推断待确认 | 时间带 Z 按 UTC 处理；created_start/end 查询参数的时区口径未验证 |

## 五、开发边界结论（对应任务书 §5）

- sxjob 本阶段**只接入职位列表查询**（唯一有证据的接口），不得当作任务同步接口。
- 职位消息生成可直接用列表项的 `title/salary_display/address/content/job_detail_url`，无需猜测详情接口。
- sxjob 数据使用独立平台命名空间 `sxjob`，与 hnwb 的职位/群/任务 ID 完全隔离。
- 群映射：sxjob 无群接口证据，外部群映射功能对 sxjob 标记「未接入」。