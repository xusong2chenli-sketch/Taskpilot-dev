# TP-SXJOB-FILTER-001 泗县招聘网职位筛选与测试拉取

状态：待方案审核；本任务不包含真实发送。目标分支：feature/TP-UI-STD-002-ui004-redesign。
创建前核实远程 HEAD：c4c0eab249363a519d15786867aa900c543d5755。
注意：docs/PROJECT_STATUS.md 仍记录旧 HEAD 6f7f8becbb6d67ba786c23e90b7253093e31b6e8，执行前先按规范核对并报告差异。

## 1. 目标与边界
参考用户本轮提供的「筛选条件·测试拉取」截图，在 TaskPilot 现有 UI 规范下实现 sxjob（泗县招聘网）职位筛选配置弹窗。左侧配置条件，右侧显示测试拉取命中结果；底部提供测试拉取、保存/确定、取消。所有条件默认 AND；关键词列表内部 OR。测试拉取仅执行真实只读 GET、展示结果，不写正式任务库、不推进同步游标、不进入发送队列、不调用企业微信、不自动发给测试群1/测试群2。本任务不实现真实发送。

开始编码前先提交简明实施方案并等待项目负责人批准。先检查 AI_DEVELOPMENT_RULES.md、PROJECT_STATUS.md、相关 ITERATION_LOG、H-014待处理交接、API/UI/安全规范及直接相关代码；核实远程HEAD、本地HEAD、工作区。H-014仍未通过的P1必须如实报告，不得绕过任何发送安全守卫。规范冲突先报告。

## 2. sxjob 已证实 API 契约
依据仓库 docs/evidence_TP-API-001-R2/sxjob_01_openapi_doc.json、sxjob_02_job_list_min.json、docs/sxjob_api_probe_report.md、taskpilot/adapters/sxjob_api_adapter.py：
- Base URL：https://www.sxjob.net/openapi
- 只读接口：GET /job/list
- 鉴权：HTTP Header X-Api-Key，严禁放 URL
- 分页：limit、offset；响应 data.limit/offset/total/list；成功业务码 200
- OpenAPI 声明的查询参数：company_id、subarea_id、category_id、is_validated、keyword、salary_low、salary_high、edu、region、work_years、created_start、created_end。
- keyword 的平台语义是匹配职位名称、职位详情、职位标签、职位福利，不等于只匹配职位名/企业名。
- 返回样例还包含 company_id/company_name、title、work_type、views、applies、welfare、expired_status_code、created_at、updated_at、republish_at、salary_low/high、edu、work_years、region、job_detail_url 等，但“响应存在字段”不代表 API 支持同名查询参数。
- 现有适配器 SXJOB_JOB_KEEP_KEYS 使用白名单；扩展字段前必须做数据最小化审查。联系人、手机号、邮箱、IP、个人账号标识等一律不得持久化或展示。
- 不得假设字典接口存在；没有可信字典时用 ID 输入或禁用并解释，不得伪造中文下拉选项。

## 3. 参考图转化为 TaskPilot 功能

A. 检索词：职位/企业关键词，最多15项、逗号分隔、去空去重；本地匹配 title 或 company_name，词间 OR。若调用平台 keyword 预筛，必须说明它会额外匹配详情/标签/福利，再做本地精确过滤。

B. 职位条件：
- 分类：subarea_id/category_id（字典缺失时输入 ID，不造字典）。
- 区域：region ID。
- 薪资下限/上限：salary_low/salary_high，单位和薪资口径需按平台定义；不得把面议或非月薪错误换算。
- 学历 edu、经验 work_years：仅有可信字典才提供标签下拉，否则输入 ID。
- 审核状态 is_validated（0待审核、1已通过）。
- 工作类型 work_type、福利 welfare、浏览量 views、投递量 applies：OpenAPI未声明相应查询参数；如需提供，必须使用已验证响应字段做本地筛选，UI明确标记“本地筛选”，不得发送未文档化 query 参数。
- 招聘状态 expired_status_code 只有返回字段证据，需核实语义后才能开放筛选。

C. 时间与推送：
- 发布时间范围使用 created_start/created_end（服务端参数）。
- updated_at/info_updated_at/republish_at 若使用，只能在字段确实存在且白名单允许后本地筛选。
- 推送状态、推送时间、添加群推送时间是 TaskPilot 本地状态，不是 sxjob API 字段；测试拉取不写任务库，因此本弹窗应禁用这些项或明确标注不适用于测试拉取。

D. 企业与数量：
- 企业关键词纳入检索词；企业去重按 company_id 优先、company_name 规范化兜底。
- 企业黑名单可作为本地规则，默认关闭并有审计；企业性质/企业标签没有字段和字典证据时禁用，不得推断。
- 数量上限默认500，可调整；显示命中总数、去重后数量、实际选取数量、截断提示。不得将截断结果说成全量。分页继续遵守现有节流、重试、页数和记录数保护；不能假设单页上限500。

E. 右侧结果：空态、拉取进度、企业名、职位名、薪资、地址、发布时间、可信状态、真实 job_detail_url；显示命中数、去重数、截断数、页数、耗时、真实/模拟来源。取消/失败/分页中断不得伪装成功或留下半成品。

## 4. 业务规则
- 空条件=不过滤；所有条件AND，关键词内部OR。
- 服务端仅传 OpenAPI 已声明参数；其他条件本地过滤。
- 服务端默认排序沿用已验证 order=-id；截断按该排序并明确告知。
- 测试拉取与正式同步隔离；不改变现有同步默认行为。用户明确保存并应用后，才可供后续 sxjob 手动同步使用；自动同步保持关闭，未经用户确认不得开启。
- 缺少真实 job_detail_url 时标记缺失，不按 ID 拼接。
- 不自动将职位分配到测试群1或测试群2；群路由是独立规则，须另行明确配置。
- API Key 从现有安全存储读取，日志/截图/报告/URL不得出现明文。

## 5. 测试与交付
L1：参数白名单、字段映射、关键词15项/中文/空格/去重、AND/OR、服务端与本地筛选、企业去重、数量上限/截断、字典缺失、非法值/日期/薪资范围、取消/鉴权失败/分页失败、测试拉取零副作用。
L2：sxjob连接测试/原手动同步/分页保护/凭据脱敏/真实短链、hnwb隔离、设置持久化、wxid精确匹配与暂停守卫。
GUI：真实 Windows 运行截图，覆盖空态、加载、成功、无结果、鉴权失败、分页失败、截断；全部脱敏。
日志：docs/test_logs/test_TP-SXJOB-FILTER-001_YYYYMMDD.log，含时间戳与Git HEAD，提交前脱敏。
报告：筛选项逐个标注服务端/本地/暂不支持及依据；完整40位Commit、修改文件、测试命令与数量、截图、已知限制；更新PROJECT_STATUS/ITERATION_LOG；新增交接，不覆盖历史。完成后停止等ChatGPT独立复审。

不得修改真实企微Sender、调度器、授权、wxid守卫或H-014整改代码，除非先单独报告并获批准。不得进行任何平台写请求或真实群发送。
