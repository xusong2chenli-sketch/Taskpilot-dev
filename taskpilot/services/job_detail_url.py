"""职位详情链接生成器（TP-API-001-R1，0.1.8-R1）。

**URL 生成规则集中在此模块**，UI 与发送逻辑不得自行拼接职位链接。

必须区分两个路径（任务书 §四）：
- /job/info：获取职位数据的 API（JobInfoService 使用），不是页面；
- /pages/jobs/detail：平台前端（疑似小程序）职位详情页面路径。
  2026-12-22 公开探测：https://www.hnwb.net/pages/jobs/detail 被兜底
  路由重定向回网站首页（HTTP 200 但内容为首页），**不能当作普通浏览器
  可直接打开的链接**；其真实访问方式（小程序环境/登录态/参数名）尚未
  验证，未经真实验证前不得声称已验证成功。

已验证的公开网页格式（2026-12-22 首页实测）：
- https://www.hnwb.net/job/{数字ID}（如 /job/2286），浏览器可直接打开，
  适合发送给企微群成员。本模块默认使用该格式。

策略：
- build(job_id)：生成浏览器可访问的网页链接（默认 /job/{id}）；
- build_miniprogram_path(job_id)：生成小程序页面路径（仅记录/展示用途，
  标注未验证，不作为可点击链接发送）；
- 页面路径与参数名可通过配置覆盖（configure），待真实验证后调整，
  调用方代码不变。
"""
from urllib.parse import quote

# 平台站点根（网页链接基地址；与 OpenAPI 根 https://www.hnwb.net/openapi 区分）
DEFAULT_SITE_BASE = "https://www.hnwb.net"
# 浏览器可访问的职位网页路径模板（首页实测 /job/{id}）
DEFAULT_WEB_PATH_TEMPLATE = "/job/{job_id}"
# 小程序职位详情页面路径（任务书给定；参数名未验证，默认 id，待真实取证）
MINIPROGRAM_DETAIL_PATH = "/pages/jobs/detail"
MINIPROGRAM_ID_PARAM_DEFAULT = "id"


class JobDetailUrlError(ValueError):
    """链接生成失败（职位 ID 非法/模板非法）。"""


class JobDetailUrlBuilder:
    """职位详情 URL 集中生成器。

    web_path_template 必须含 {job_id} 占位符；job_id 只允许字母数字与
    下划线/连字符（防路径注入），其余字符拒绝。
    """

    def __init__(self, site_base: str = DEFAULT_SITE_BASE,
                 web_path_template: str = DEFAULT_WEB_PATH_TEMPLATE,
                 miniprogram_id_param: str = MINIPROGRAM_ID_PARAM_DEFAULT):
        self.site_base = str(site_base or DEFAULT_SITE_BASE).rstrip("/")
        self.web_path_template = str(web_path_template or DEFAULT_WEB_PATH_TEMPLATE)
        self.miniprogram_id_param = str(miniprogram_id_param or MINIPROGRAM_ID_PARAM_DEFAULT)
        if "{job_id}" not in self.web_path_template:
            raise JobDetailUrlError("网页路径模板必须包含 {job_id} 占位符")

    @staticmethod
    def _validate_job_id(job_id) -> str:
        text = str(job_id or "").strip()
        if not text:
            raise JobDetailUrlError("职位 ID 为空：无法生成详情链接")
        if not all(ch.isalnum() or ch in "_-" for ch in text):
            raise JobDetailUrlError(f"职位 ID 含非法字符：{text!r}（仅允许字母数字/_/-）")
        return text

    def build(self, job_id) -> str:
        """浏览器可访问的职位网页链接（默认 https://www.hnwb.net/job/{id}）。"""
        jid = self._validate_job_id(job_id)
        path = self.web_path_template.format(job_id=quote(jid, safe="_-"))
        return self.site_base + path

    def build_miniprogram_path(self, job_id) -> dict:
        """小程序职位详情页面路径（**未验证**，仅记录用途）。

        返回 {"path", "query", "verified": False, "note"}：参数名默认 id，
        真实参数名/登录态要求须以平台取证为准，不得据此宣称链接可用。
        """
        jid = self._validate_job_id(job_id)
        return {"path": MINIPROGRAM_DETAIL_PATH,
                "query": {self.miniprogram_id_param: jid},
                "verified": False,
                "note": "小程序页面路径：普通浏览器访问被重定向回首页（2026-12-22 实测）；"
                        "参数名与访问环境未经真实验证，不作为可发送链接"}