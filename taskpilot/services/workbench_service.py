"""TP-UI-003：工作台只读服务（任务书 §5/§12）。

UI 只调用本服务与既有 Service，不在控件中拼 SQL。全部数据来自
SQLite 真实查询/既有配置服务；空数据显示 0/空状态，不虚构任何数字。

接口清单（任务报告须列签名/字段来源/测试）：
- WorkbenchService.get_stats() -> dict            四卡＋扩展统计（repo.workbench_stats）
- WorkbenchService.list_tasks(keyword, status, platform, limit) -> list[dict]
                                                  任务列表（repo.workbench_tasks，附 platform 归类）
- WorkbenchService.get_task_detail(task_id) -> dict|None
                                                  详情＋执行统计＋内容账簿（repo.get/
                                                  task_execution_summary/task_content_ledger）
- WorkbenchService.get_platform_states() -> dict  hnwb/sxjob 独立状态（ApiConfigService.get_config，
                                                  只输出掩码/状态，绝不输出 Key 原文）
- WorkbenchService.get_system_states() -> dict    六项系统运行状态（节点/数据库/平台同步/调度/发送引擎/授权）
- WorkbenchService.get_events(limit, level, source) -> list[dict]
                                                  运行事件流（repo.runtime_events）
- WorkbenchService.export_events(path, limit) -> int
                                                  导出事件为 UTF-8 文本（仅脱敏事件文本）

控制操作（暂停/继续/停止）不在本服务实现：调度器无 pause/resume API，
底部控制栏按任务书 §3.6 由 MainWindow 调既有真实服务（自动同步开关/
任务状态服务），未实现的操作禁用并说明原因。
"""
from ..repository import TaskRepository
from ..time_utils import business_now
from .api_config_service import (ApiConfigService, PLATFORM_HNWB, PLATFORM_SXJOB,
                                 PLATFORM_LABELS, MODE_REAL,
                                 STATE_UNCONFIGURED, STATE_MOCK_ONLY,
                                 STATE_REAL_CONFIGURED, STATE_CONNECTED_VERIFIED)
from .license_service import LicenseService
from .node_service import NodeService

# 平台连接状态 → 中文显示（真实口径，不伪造"已连接"）
_CONN_LABELS = {
    STATE_UNCONFIGURED: "未配置",
    STATE_MOCK_ONLY: "模拟模式",
    STATE_REAL_CONFIGURED: "已配置·待验证",
    STATE_CONNECTED_VERIFIED: "连接正常（只读验证）",
}


class WorkbenchService:
    def __init__(self, repo: TaskRepository, node_service=None,
                 api_configs: dict | None = None):
        self.repo = repo
        self.node = node_service or NodeService(repo.db)
        # 每平台独立 ApiConfigService 实例（R2 双平台架构，互不影响）
        self.api_configs = api_configs or {
            PLATFORM_HNWB: ApiConfigService(repo, platform=PLATFORM_HNWB),
            PLATFORM_SXJOB: ApiConfigService(repo, platform=PLATFORM_SXJOB),
        }

    # ---- 统计卡片 ----

    def get_stats(self) -> dict:
        # TP-INT-001 P1：今日统计固定 Asia/Shanghai 业务日期，不随系统时区漂移
        today = business_now().strftime("%Y-%m-%d")
        return self.repo.workbench_stats(today)

    # ---- 任务列表 / 详情 ----

    def list_tasks(self, keyword: str = "", status=None, platform=None,
                   limit: int = 500) -> list[dict]:
        return self.repo.workbench_tasks(keyword=(keyword or "").strip(),
                                         status=status or None,
                                         platform=platform or None, limit=limit)

    def get_task_detail(self, task_id: int):
        task = self.repo.get(int(task_id))
        if task is None:
            return None
        summary = self.repo.task_execution_summary(int(task_id))
        ledger = self.repo.task_content_ledger(int(task_id))
        total = summary["total_attempts"] if summary else 0
        done = (summary["success"] + summary["failed"] + summary["needs_review"]) if summary else 0
        return {"task": task, "summary": summary, "ledger": ledger,
                "progress": {"done": done, "total": total,
                             "percent": round(done * 100.0 / total, 1) if total else 0.0,
                             "note": "口径：按执行记录统计（完成=成功+失败+待核验；在途不计入完成）"}}

    # ---- 平台状态（双平台独立，互不影响） ----

    def get_platform_states(self) -> dict:
        out = {}
        for name, svc in self.api_configs.items():
            try:
                cfg = svc.get_config()
            except Exception:
                # 单平台配置异常不影响另一平台展示（任务书 §5.6）
                out[name] = {"label": PLATFORM_LABELS.get(name, name),
                             "state": "error", "state_label": "配置读取异常",
                             "mode": "", "auto_sync": False,
                             "last_sync_at": "", "last_sync_error": "配置读取异常",
                             "last_sync_result": None}
                continue
            state = str(cfg.get("connection_state") or STATE_UNCONFIGURED)
            mode = str(cfg.get("api_mode") or "mock")
            error = cfg.get("last_sync_error")
            if error:
                label = "同步异常"
            else:
                label = _CONN_LABELS.get(state, "待验证")
            out[name] = {"label": PLATFORM_LABELS.get(name, name),
                         "state": state, "state_label": label,
                         "mode": mode, "mode_label": "真实只读" if mode == MODE_REAL else "模拟",
                         "auto_sync": bool(cfg.get("auto_sync_enabled")),
                         "last_sync_at": cfg.get("last_sync_at") or "",
                         "last_sync_error": error or "",
                         "last_sync_result": cfg.get("last_sync_result")}
            # 绝不携带 api_key 原文/密文
        return out

    # ---- 系统运行状态卡（六项，全部真实口径） ----

    def get_system_states(self) -> dict:
        node = self.node.get_node()
        node_ok = self.node.is_active()
        try:
            self.repo.workbench_stats(business_now().strftime("%Y-%m-%d"))
            db_ok, db_note = True, "读写正常"
        except Exception as e:
            db_ok, db_note = False, f"访问异常：{type(e).__name__}"
        platforms = self.get_platform_states()
        sync_notes = []
        for name, st in platforms.items():
            sync_notes.append(f"{name}：{st['state_label']}")
        sync_ok = any(st["state"] == STATE_CONNECTED_VERIFIED for st in platforms.values())
        # 发送引擎按真实开关如实反映（默认关闭＝模拟；开启＝真实键鼠发送可用）
        try:
            from .settings_service import SettingsService
            real_send = SettingsService(self.repo).get_real_send()
        except Exception:  # noqa: BLE001 —— 状态读取异常按关闭处理（fail closed）
            real_send = False
        return {
            "node": {"ok": node_ok,
                     "label": "企业微信节点",
                     "note": ("已配置（wxid 精确匹配）" if node_ok
                              else f"未就绪（{node.get('state') or '未配置'}）"),
                     "wxid": node.get("wxid") or ""},
            "database": {"ok": db_ok, "label": "数据库", "note": db_note},
            "sync": {"ok": sync_ok, "label": "平台同步", "note": "；".join(sync_notes)},
            "scheduler": {"ok": True, "label": "调度服务",
                          "note": ("随应用运行（真实发送已开启）" if real_send
                                   else "随应用运行（模拟发送）")},
            "sender": {"ok": real_send, "label": "发送引擎",
                       "note": ("真实模式（模拟人工键鼠发送企业微信群）" if real_send
                                else "模拟模式（真实发送未开启，可在系统设置开启）")},
            "license": self._license_state(),
        }

    def _license_state(self) -> dict:
        """授权服务真实状态（TP-LIC-001 接入，只读校验不落库）。

        三态如实：占位模式（未配置校验密钥）→ 未接入；未激活/校验未通过 → 未授权；
        已授权 → 正常（标注模拟签发）。绝不伪造授权结论。"""
        try:
            st = LicenseService(self.repo).status(persist=False)
        except Exception as e:  # noqa: BLE001 —— 授权查询异常不得拖垮工作台
            return {"ok": False, "label": "授权服务",
                    "note": f"状态获取异常：{type(e).__name__}"}
        if st.get("mode") == "placeholder":
            return {"ok": None, "label": "授权服务",
                    "note": "占位模式（校验密钥未配置，不校验授权）"}
        if st.get("licensed"):
            note = "模拟签发·离线宽限中" if st.get("offline_grace") else "模拟签发（服务器未部署）"
            if st.get("expires_at"):
                note += f"·至 {st['expires_at'][:10]}"
            return {"ok": True, "label": "授权服务", "note": note}
        return {"ok": False, "label": "授权服务",
                "note": st.get("message") or st.get("reason") or "未授权"}

    # ---- 运行事件流 / 导出 ----

    def get_events(self, limit: int = 300, level=None, source=None) -> list[dict]:
        return self.repo.runtime_events(limit=limit, level=level or None,
                                        source=source or None)

    def export_events(self, path, limit: int = 1000) -> int:
        """导出运行事件为 UTF-8 文本（仅事件文本，不含配置/Key/原始报文）。
        返回导出条数。"""
        events = self.get_events(limit=limit)
        lines = [f"{e['time']} [{e['level'].upper()}] [{e['source']}] "
                 f"任务{e['task_id'] if e['task_id'] is not None else '—'} {e['text']}"
                 for e in events]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + ("\n" if lines else ""))
        return len(events)