"""职位标准对象与职位消息构建（TP-API-001-R1，0.1.8-R1）。

统一中间表示：真实平台 /job/info 与模拟数据源都转换成 JobInfo 标准对象，
消息生成、链接生成、UI 展示只认本对象——未来外部字段变化只改 Adapter/
JobInfoService 的映射层，不影响 UI、SQLite 与调度器。

真实性边界（必须遵守）：
- 字段映射依据任务书给定接口与后续核对的 OpenAPI；**未经真实响应验证的
  字段在文档中标注"待验证"**，不得声称已完成真实字段核对。
- 缺少职位信息时记录错误，绝不生成虚假职位内容（JobMessageBuilder 对
  空职位/缺 ID 明确报错，不静默填充）。
- 职位信息与详情链接分别保存（JobInfo 与 JobDetailUrlBuilder 职责分离）。
- 消息模板可配置（存 app_settings，见 JobMessageBuilder），不硬编码在
  发送代码中；真实企微发送仍禁用，本模块只生成文本。
"""
from dataclasses import dataclass, field
from typing import Optional

# 消息模板存储键（app_settings 单键，零迁移；缺键回退默认模板）
JOB_MESSAGE_TEMPLATE_KEY = "job_message_template"

# 默认模板：字段占位符 {name} {salary} {location} {description} {url}
# 多职位任务按模板逐职位生成后拼接（模板本身不含职位数量假设）
DEFAULT_JOB_MESSAGE_TEMPLATE = (
    "【职位招聘】\n"
    "\n"
    "职位名称：{name}\n"
    "薪资待遇：{salary}\n"
    "工作地点：{location}\n"
    "\n"
    "职位介绍：{description}\n"
    "\n"
    "查看职位详情：\n"
    "{url}"
)

# 字段缺失时的占位文案（明确标注缺失，不虚构内容）
MISSING_FIELD_TEXT = "（未提供）"


@dataclass
class JobInfo:
    """职位标准对象（TaskPilot 内部约定字段名，非外部 API 字段名）。

    simulated=True 表示数据来自模拟源；真实源必须为 False 且带
    source_detail 说明取证方式。raw 保留脱敏后的原始响应供追溯。
    """
    job_id: str = ""                 # 职位唯一 ID（字符串化保存，兼容数字/字符串源）
    name: str = ""                   # 职位名称
    salary: str = ""                 # 薪资（原样保留平台文案，不做数值解析）
    location: str = ""               # 工作地点
    description: str = ""            # 职位描述
    requirements: str = ""           # 招聘要求
    simulated: bool = True           # 是否模拟数据
    source_detail: str = ""          # 数据来源说明（接口路径/模拟标注）
    raw: dict = field(default_factory=dict)  # 脱敏原始响应（不含凭据）

    def missing_fields(self) -> list:
        """消息模板核心字段中缺失的项（空串视为缺失）。"""
        core = {"name": self.name, "salary": self.salary,
                "location": self.location, "description": self.description}
        return [k for k, v in core.items() if not str(v or "").strip()]

    def to_dict(self) -> dict:
        return {"job_id": self.job_id, "name": self.name, "salary": self.salary,
                "location": self.location, "description": self.description,
                "requirements": self.requirements, "simulated": self.simulated,
                "source_detail": self.source_detail}


class JobMessageError(ValueError):
    """职位消息生成失败（缺职位/缺 ID/模板非法）。消息不含凭据。"""


class JobMessageBuilder:
    """职位群消息文本生成器（模板可配置，集中管理）。

    - 单职位：按模板填充；缺失字段用 MISSING_FIELD_TEXT 明确标注。
    - 多职位：逐职位生成后以分隔线拼接；**绝不静默丢弃任何职位**。
    - 空职位列表 / 职位缺 ID：抛 JobMessageError，由调用方记录错误，
      不生成虚假内容。
    - 模板来自 app_settings（configure_template 保存），重启保留；
      模板含未知占位符时拒绝保存（防发送时 KeyError）。
    """

    ALLOWED_PLACEHOLDERS = {"name", "salary", "location", "description", "url", "job_id"}
    MULTI_JOB_SEPARATOR = "\n\n————————————\n\n"

    def __init__(self, repo=None, url_builder=None):
        self.repo = repo
        self.url_builder = url_builder

    # ---- 模板管理 ----
    def get_template(self) -> str:
        if self.repo is None:
            return DEFAULT_JOB_MESSAGE_TEMPLATE
        raw = self.repo.get_setting(JOB_MESSAGE_TEMPLATE_KEY)
        return raw if raw else DEFAULT_JOB_MESSAGE_TEMPLATE

    def configure_template(self, template: str) -> str:
        """校验并保存消息模板。空模板/未知占位符拒绝（ValueError）。"""
        text = str(template or "").strip()
        if not text:
            raise ValueError("消息模板不能为空")
        import re
        names = set(re.findall(r"\{(\w+)\}", text))
        unknown = names - self.ALLOWED_PLACEHOLDERS
        if unknown:
            raise ValueError(f"消息模板含未知占位符：{sorted(unknown)}"
                             f"（允许：{sorted(self.ALLOWED_PLACEHOLDERS)}）")
        if self.repo is not None:
            self.repo.set_setting(JOB_MESSAGE_TEMPLATE_KEY, text)
        return text

    # ---- 消息生成 ----
    def build_single(self, job: JobInfo, detail_url: str = "") -> str:
        """单职位消息。job 缺 ID 时拒绝；URL 缺省用 url_builder 生成。"""
        if job is None:
            raise JobMessageError("职位信息缺失：无法生成职位消息（不生成虚假内容）")
        if not str(job.job_id or "").strip():
            raise JobMessageError("职位 ID 缺失：无法生成职位消息与详情链接")
        url = str(detail_url or "").strip()
        if not url and self.url_builder is not None:
            url = self.url_builder.build(job.job_id)
        values = {
            "name": job.name or MISSING_FIELD_TEXT,
            "salary": job.salary or MISSING_FIELD_TEXT,
            "location": job.location or MISSING_FIELD_TEXT,
            "description": job.description or MISSING_FIELD_TEXT,
            "url": url or MISSING_FIELD_TEXT,
            "job_id": job.job_id,
        }
        template = self.get_template()
        try:
            return template.format(**values)
        except (KeyError, IndexError, ValueError) as e:
            raise JobMessageError(f"消息模板渲染失败：{e}（请检查模板占位符）") from None

    def build_for_task(self, jobs: list, detail_urls: Optional[dict] = None) -> dict:
        """任务级消息生成：jobs 为该任务关联的职位列表（顺序即展示顺序）。

        返回 {"ok", "message", "job_ids", "errors", "simulated"}：
        - 空列表 → ok=False + 明确错误（不静默产出空消息）；
        - 多职位 → 全部生成拼接，任一职位失败则 ok=False 且 errors 逐条
          记录（明确拒绝，不静默丢失部分职位）；
        - detail_urls：{job_id: url} 可选覆盖（调用方已生成链接时传入）。
        """
        jobs = list(jobs or [])
        if not jobs:
            return {"ok": False, "message": "", "job_ids": [],
                    "errors": ["任务未关联任何职位：无法生成职位消息"], "simulated": True}
        urls = dict(detail_urls or {})
        parts, errors, job_ids = [], [], []
        for job in jobs:
            jid = str(getattr(job, "job_id", "") or "")
            job_ids.append(jid)
            try:
                parts.append(self.build_single(job, detail_url=urls.get(jid, "")))
            except JobMessageError as e:
                errors.append(f"职位 {jid or '(无ID)'}：{e}")
        if errors:
            return {"ok": False, "message": "", "job_ids": job_ids,
                    "errors": errors, "simulated": all(j.simulated for j in jobs)}
        return {"ok": True, "message": self.MULTI_JOB_SEPARATOR.join(parts),
                "job_ids": job_ids, "errors": [],
                "simulated": all(j.simulated for j in jobs)}