"""sxjob 职位筛选与测试拉取弹窗（TP-SXJOB-FILTER-001，环节一）。

布局（获批方案 §2）：左侧 QScrollArea 条件表单（服务端/本地/禁用标注），
右侧统计行＋结果表＋状态机，底部按钮栏。模态、可缩放（最小 900×600）。

安全边界：
- 「测试拉取」只读：经主窗口 submit_platform_query 后台通道执行
  JobFilterService.test_pull（真实 GET /job/list），不写 tasks 表、
  不推进游标、不触发任何发送路径；
- 「保存筛选条件」仅写 app_settings 单键 JSON（保存≠导入，本弹窗
  不存在任何导入入口）；
- 界面与结果表不含 API Key，不含个人字段（服务端白名单裁剪）。
"""
import json
import logging

from PySide6.QtCore import Qt, QDate, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog,
                               QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QScrollArea, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ...services.job_filter_service import (FILTER_CONFIG_KEY, FilterResult,
                                           JobFilterService, config_hash,
                                           default_filter_config,
                                           normalize_config, validate_config)
from ..components.feedback import hint
from ..styles import theme

logger = logging.getLogger(__name__)

LOCAL_BADGE = "（本地筛选）"


def _card(title_text, body_spacing=10):
    """卡片（蓝头＋白体，与各页 _card_frame 同规范，弹窗内独立实现）。"""
    frame = QFrame()
    frame.setObjectName("Card")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    header = QFrame()
    header.setObjectName("CardBlueHeader")
    header.setFixedHeight(34)
    hl = QHBoxLayout(header)
    hl.setContentsMargins(12, 0, 12, 0)
    title = QLabel(title_text)
    title.setObjectName("CardHeaderWhite")
    hl.addWidget(title)
    outer.addWidget(header)
    body = QWidget()
    body.setObjectName("CardBody")
    lay = QVBoxLayout(body)
    lay.setContentsMargins(14, 10, 14, 12)
    lay.setSpacing(body_spacing)
    outer.addWidget(body, 1)
    return frame, lay


class JobFilterDialog(QDialog):
    """筛选配置 + 测试拉取弹窗。win 用于只读后台通道与 Key 解密。"""

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.setWindowTitle("泗县招聘网 · 职位筛选与测试拉取（TP-SXJOB-FILTER-001）")
        self.resize(1080, 720)
        self.setMinimumSize(900, 600)
        self._running = False
        self._cancel_requested = False
        self._progress = {"pages": 0, "fetched": 0, "selected": 0}
        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(300)
        self._progress_timer.timeout.connect(self._tick_progress)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)
        root.addWidget(hint(
            "环节一（筛选）：配置条件后「测试拉取」经 sxjob 真实只读 GET 拉取并本地过滤，"
            "结果仅存内存——不写入任务库、不推进同步游标、不触发企业微信。"
            "保存筛选条件 ≠ 导入职位；导入/群分配/真实发送为后续独立环节，本弹窗不提供。"
            "推送状态、群推送时间等属于 TaskPilot 本地发送状态，与本筛选无关，不在此处配置。",
            "warn"))

        body = QGridLayout()
        body.setHorizontalSpacing(theme.SPACING)
        body.setVerticalSpacing(theme.SPACING)
        body.setColumnStretch(0, 5)
        body.setColumnStretch(1, 7)
        root.addLayout(body, 1)
        body.addWidget(self._build_form_card(), 0, 0, Qt.AlignTop)
        body.addWidget(self._build_result_card(), 0, 1)
        body.setRowStretch(1, 1)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.pull_btn = QPushButton("测试拉取（真实只读）")
        self.pull_btn.clicked.connect(self.start_pull)
        self.cancel_btn = QPushButton("取消拉取")
        self.cancel_btn.setProperty("btnKind", "secondary")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.request_cancel)
        self.save_btn = QPushButton("保存筛选条件")
        self.save_btn.setProperty("btnKind", "secondary")
        self.save_btn.clicked.connect(self.save_config)
        close_btn = QPushButton("关闭")
        close_btn.setProperty("btnKind", "secondary")
        close_btn.clicked.connect(self._close)
        bar.addWidget(self.pull_btn)
        bar.addWidget(self.cancel_btn)
        bar.addWidget(self.save_btn)
        bar.addStretch(1)
        bar.addWidget(close_btn)
        root.addLayout(bar)

        self._form_widgets = []   # 拉取期间统一禁用/恢复
        self._load_config()
        self._show_state("empty")

    # ---------- 左列：条件表单 ----------

    def _build_form_card(self):
        card, lay = _card("筛选条件（标注＝筛选通道）")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        form = QFormLayout(inner)
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)
        add = form.addRow

        self.keywords = QLineEdit()
        self.keywords.setPlaceholderText("逗号分隔，最多 15 项；本地按职位名/企业名包含匹配（OR）")
        add("检索词 " + LOCAL_BADGE, self.keywords)

        self.use_server_kw = QCheckBox(
            "附加平台关键词预筛（宽匹配：名称/详情/标签/福利，仅单个检索词时生效）")
        add("", self.use_server_kw)

        self.company_kw = QLineEdit()
        self.company_kw.setPlaceholderText("企业名包含匹配")
        add("企业关键词 " + LOCAL_BADGE, self.company_kw)

        self.company_id = QLineEdit()
        self.company_id.setPlaceholderText("sxjob 数字 ID")
        add("企业 ID（服务端）", self.company_id)
        self.subarea_id = QLineEdit()
        self.subarea_id.setPlaceholderText("数字 ID（平台未提供字典接口，不伪造下拉）")
        add("职位大类（服务端）", self.subarea_id)
        self.category_id = QLineEdit()
        self.category_id.setPlaceholderText("数字 ID")
        add("职位分类（服务端）", self.category_id)
        self.region = QLineEdit()
        self.region.setPlaceholderText("数字 ID")
        add("区域（服务端）", self.region)
        self.edu = QLineEdit()
        self.edu.setPlaceholderText("数字 ID")
        add("学历（服务端）", self.edu)
        self.work_years = QLineEdit()
        self.work_years.setPlaceholderText("数字 ID")
        add("经验（服务端）", self.work_years)

        self.is_validated = QComboBox()
        self.is_validated.addItem("全部", "")
        self.is_validated.addItem("0 待审核", "0")
        self.is_validated.addItem("1 已通过", "1")
        add("审核状态（服务端）", self.is_validated)

        sal_row = QHBoxLayout()
        self.salary_low = QSpinBox()
        self.salary_low.setRange(0, 999999)
        self.salary_low.setSpecialValueText("不限")
        self.salary_low.setSuffix(" 元")
        self.salary_high = QSpinBox()
        self.salary_high.setRange(0, 999999)
        self.salary_high.setSpecialValueText("不限")
        self.salary_high.setSuffix(" 元")
        sal_row.addWidget(QLabel("下限"))
        sal_row.addWidget(self.salary_low, 1)
        sal_row.addWidget(QLabel("上限"))
        sal_row.addWidget(self.salary_high, 1)
        sal_wrap = QWidget()
        sal_wrap.setLayout(sal_row)
        add("薪资（服务端）", sal_wrap)

        self.date_enable = QCheckBox("启用发布时间范围（服务端 created_start/end）")
        add("", self.date_enable)
        date_row = QHBoxLayout()
        self.created_start = QDateEdit()
        self.created_start.setCalendarPopup(True)
        self.created_start.setDate(QDate.currentDate().addDays(-7))
        self.created_end = QDateEdit()
        self.created_end.setCalendarPopup(True)
        self.created_end.setDate(QDate.currentDate())
        self.created_start.setEnabled(False)
        self.created_end.setEnabled(False)
        self.date_enable.toggled.connect(self.created_start.setEnabled)
        self.date_enable.toggled.connect(self.created_end.setEnabled)
        date_row.addWidget(self.created_start, 1)
        date_row.addWidget(QLabel("至"))
        date_row.addWidget(self.created_end, 1)
        date_wrap = QWidget()
        date_wrap.setLayout(date_row)
        add("发布时间", date_wrap)

        self.work_type = QLineEdit()
        self.work_type.setPlaceholderText("如 全职 / 兼职，匹配平台 work_type_value 文案")
        add("工作类型 " + LOCAL_BADGE, self.work_type)
        self.welfare_id = QLineEdit()
        self.welfare_id.setPlaceholderText("福利字典 ID（精确匹配 welfare 串内 ,id,）")
        add("福利 ID " + LOCAL_BADGE, self.welfare_id)
        self.views_min = QSpinBox()
        self.views_min.setRange(0, 9999999)
        self.views_min.setSpecialValueText("不限")
        add("浏览量≥ " + LOCAL_BADGE, self.views_min)
        self.applies_min = QSpinBox()
        self.applies_min.setRange(0, 9999999)
        self.applies_min.setSpecialValueText("不限")
        add("投递量≥ " + LOCAL_BADGE, self.applies_min)

        self.expired_note = QLabel(
            "招聘状态（expired_status_code）筛选：暂不支持——平台字段语义未核实，"
            "不提供该条件（不猜测）。")
        self.expired_note.setWordWrap(True)
        self.expired_note.setObjectName("PageSubtitle")
        add("招聘状态", self.expired_note)

        self.dedup = QCheckBox("企业去重（company_id 优先，企业名规范化兜底）")
        self.dedup.setChecked(True)
        add("", self.dedup)

        self.blacklist_enabled = QCheckBox("启用企业黑名单")
        add("", self.blacklist_enabled)
        self.blacklist = QLineEdit()
        self.blacklist.setPlaceholderText("逗号分隔，命中企业名即剔除（结果统计含剔除数）")
        self.blacklist.setEnabled(False)
        self.blacklist_enabled.toggled.connect(self.blacklist.setEnabled)
        add("黑名单 " + LOCAL_BADGE, self.blacklist)

        self.max_count = QSpinBox()
        self.max_count.setRange(1, 2000)
        self.max_count.setValue(500)
        add("数量上限 " + LOCAL_BADGE, self.max_count)

        note = QLabel("服务端参数中除 limit/offset/order 外尚未逐个实测；若平台报错将自动回落为"
                      "纯分页＋本地筛选，并在结果区标注。薪资条件按平台数值字段判断，"
                      "面议（字段缺失）职位不命中。")
        note.setWordWrap(True)
        note.setObjectName("PageSubtitle")
        add("", note)

        self._form_widgets = [
            self.keywords, self.use_server_kw, self.company_kw, self.company_id,
            self.subarea_id, self.category_id, self.region, self.edu,
            self.work_years, self.is_validated, self.salary_low, self.salary_high,
            self.date_enable, self.created_start, self.created_end, self.work_type,
            self.welfare_id, self.views_min, self.applies_min, self.dedup,
            self.blacklist_enabled, self.blacklist, self.max_count]
        return card

    # ---------- 右列：结果区 ----------

    def _build_result_card(self):
        card, lay = _card("测试拉取结果（仅内存 · 真实只读）")
        self.stat_label = QLabel()
        self.stat_label.setWordWrap(True)
        self.stat_label.setObjectName("HintInfo")
        lay.addWidget(self.stat_label)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["企业名", "职位名", "薪资", "地址", "发布时间", "审核状态", "详情链接"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        lay.addWidget(self.table, 1)
        self.hint_label = QLabel()
        self.hint_label.setWordWrap(True)
        self.hint_label.setObjectName("PageSubtitle")
        lay.addWidget(self.hint_label)
        return card

    def _show_state(self, state, text=""):
        if state == "empty":
            self.stat_label.setText(
                "尚未拉取：点击「测试拉取」后，结果将显示在此处"
                "（真实 sxjob 只读数据，不落库）。")
            self.table.setRowCount(0)
            self.hint_label.setText(
                "状态机：空态 → 拉取进度 → 成功列表 / 无结果 / 鉴权失败 / "
                "分页失败（失败不保留半成品，可修正条件重试）。")
        elif state == "running":
            self.stat_label.setText(f"拉取中… {text}")
        elif state == "error":
            self.stat_label.setText(f"拉取失败：{text}")
            self.table.setRowCount(0)
        elif state == "canceled":
            self.stat_label.setText(f"已取消。{text}（取消不伪装成功）")
            self.table.setRowCount(0)
        elif state == "empty_result":
            self.stat_label.setText(f"拉取成功但无命中职位。{text}")
            self.table.setRowCount(0)
        else:
            self.stat_label.setText(text)

    def _render(self, res: FilterResult):
        rows = []
        for it in res.items:
            created = str(it.get("created_at") or "")[:10] or "—"
            valid = it.get("is_validated")
            rows.append([
                str(it.get("company_name") or "—"),
                str(it.get("title") or "—"),
                str(it.get("salary_display") or "面议/未提供"),
                str(it.get("address") or "—"),
                created,
                {0: "待审核", 1: "已通过"}.get(valid if isinstance(valid, int) else None, "—"),
                str(it.get("job_detail_url") or "缺失（不按 ID 拼接）"),
            ])
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                self.table.setItem(r, c, QTableWidgetItem(v))
        tail = []
        if res.stopped_by_limit:
            tail.append("已达数量上限（结果非全量，可上调上限重试）")
        if res.degraded:
            tail.append(f"服务端参数失败已降级本地筛选：{res.degraded_reason}")
        if res.blacklist_removed:
            tail.append(f"黑名单剔除 {res.blacklist_removed} 条")
        line = (f"命中 {res.hit_before_dedup}｜去重剔除 {res.dedup_removed}｜选取 {len(res.items)}｜"
                f"{res.pages_fetched} 页 / {res.fetched_raw} 条原始｜耗时 {res.elapsed_s:.1f}s｜"
                f"服务端 total={res.server_total}｜来源=真实 sxjob 只读｜{res.pulled_at}｜"
                f"条件摘要 {res.config_hash}")
        if tail:
            line += "\n" + "；".join(tail)
        if res.notes:
            line += "\n" + "；".join(res.notes)
        self._show_state("success" if rows else "empty_result", line)
        if not rows:
            self.hint_label.setText("无命中：请放宽条件重试（服务端参数可能被平台忽略或过严）。")
        else:
            self._show_state("success", line)

    # ---------- 配置读写（保存≠导入） ----------

    def _cfg_dict(self) -> dict:
        return normalize_config({
            "keywords": self.keywords.text(),
            "use_server_keyword": self.use_server_kw.isChecked(),
            "company_keyword": self.company_kw.text().strip(),
            "company_id": self.company_id.text().strip(),
            "subarea_id": self.subarea_id.text().strip(),
            "category_id": self.category_id.text().strip(),
            "region": self.region.text().strip(),
            "edu": self.edu.text().strip(),
            "work_years": self.work_years.text().strip(),
            "is_validated": self.is_validated.currentData(),
            "salary_low": ("" if self.salary_low.value() == self.salary_low.minimum()
                           else str(self.salary_low.value())),
            "salary_high": ("" if self.salary_high.value() == self.salary_high.minimum()
                            else str(self.salary_high.value())),
            "created_start": (self.created_start.date().toString("yyyy-MM-dd")
                              if self.date_enable.isChecked() else ""),
            "created_end": (self.created_end.date().toString("yyyy-MM-dd")
                            if self.date_enable.isChecked() else ""),
            "work_type_text": self.work_type.text().strip(),
            "welfare_id": self.welfare_id.text().strip(),
            "views_min": "" if self.views_min.value() == 0 else str(self.views_min.value()),
            "applies_min": "" if self.applies_min.value() == 0 else str(self.applies_min.value()),
            "dedup_companies": self.dedup.isChecked(),
            "blacklist_enabled": self.blacklist_enabled.isChecked(),
            "blacklist_keywords": self.blacklist.text(),
            "max_count": self.max_count.value(),
        })

    def _load_config(self):
        try:
            raw = self.win.repo.get_setting(FILTER_CONFIG_KEY)
            cfg = json.loads(raw) if raw else default_filter_config()
        except Exception:
            cfg = default_filter_config()
        cfg = normalize_config(cfg)
        self.keywords.setText(cfg["keywords"])
        self.use_server_kw.setChecked(cfg["use_server_keyword"])
        self.company_kw.setText(cfg["company_keyword"])
        for attr, key in (("company_id", "company_id"), ("subarea_id", "subarea_id"),
                          ("category_id", "category_id"), ("region", "region"),
                          ("edu", "edu"), ("work_years", "work_years"),
                          ("work_type", "work_type_text"), ("welfare_id", "welfare_id"),
                          ("blacklist", "blacklist_keywords")):
            getattr(self, attr).setText(str(cfg[key]))
        idx = self.is_validated.findData(cfg["is_validated"])
        self.is_validated.setCurrentIndex(idx if idx >= 0 else 0)
        for attr, key in (("salary_low", "salary_low"), ("salary_high", "salary_high")):
            spin = getattr(self, attr)
            try:
                spin.setValue(max(spin.minimum(), int(cfg[key] or 0)))
            except (TypeError, ValueError):
                spin.setValue(spin.minimum())
        for attr, key in (("views_min", "views_min"), ("applies_min", "applies_min")):
            spin = getattr(self, attr)
            try:
                spin.setValue(max(0, int(cfg[key] or 0)))
            except (TypeError, ValueError):
                spin.setValue(0)
        self.dedup.setChecked(cfg["dedup_companies"])
        self.blacklist_enabled.setChecked(cfg["blacklist_enabled"])
        self.blacklist.setEnabled(cfg["blacklist_enabled"])
        self.max_count.setValue(cfg["max_count"])
        for attr, key in (("created_start", "created_start"), ("created_end", "created_end")):
            text = str(cfg[key] or "")
            if text:
                d = QDate.fromString(text, "yyyy-MM-dd")
                if d.isValid():
                    getattr(self, attr).setDate(d)
        self.date_enable.setChecked(bool(cfg["created_start"] or cfg["created_end"]))

    def save_config(self):
        cfg = self._cfg_dict()
        errors = validate_config(cfg)
        if errors:
            QMessageBox.warning(self, "条件校验失败", "；".join(errors))
            return
        try:
            self.win.repo.set_setting(FILTER_CONFIG_KEY,
                                      json.dumps(cfg, ensure_ascii=False))
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", f"筛选条件保存失败：{exc}")
            return
        QMessageBox.information(
            self, "已保存筛选条件",
            f"筛选条件已保存（条件摘要 {config_hash(cfg)}）。\n"
            "注意：保存条件 ≠ 导入职位；本弹窗不提供导入/群分配/发送功能。")

    # ---------- 测试拉取（后台只读通道） ----------

    def start_pull(self):
        if self._running:
            return
        cfg = self._cfg_dict()
        errors = validate_config(cfg)
        if errors:
            QMessageBox.warning(self, "条件校验失败", "；".join(errors))
            return
        api_cfg = self.win.api_configs.get("sxjob")
        if api_cfg is None:
            QMessageBox.warning(self, "未配置", "sxjob 平台配置服务不可用。")
            return
        stored = api_cfg.get_config()   # Key 仅此刻内存解密，绝不入日志/界面
        if not stored.get("base_url") or not stored.get("api_key"):
            QMessageBox.warning(self, "未配置",
                                "请先在「平台数据同步」保存 sxjob API 地址与 Key。")
            return
        from ...adapters.sxjob_api_adapter import SxjobReadonlyClient
        client = SxjobReadonlyClient(stored.get("base_url"), stored.get("api_key"))
        service = JobFilterService(client, cfg)

        def _work():
            # PlatformQueryWorker.finished 仅回传 dict（workers.py:156），
            # FilterResult 须装箱传输，避免被替换成 {"ok": True} 丢结果。
            res = service.test_pull(
                progress_cb=lambda p, f, s: self._progress.update(
                    pages=p, fetched=f, selected=s),
                cancel_cb=lambda: self._cancel_requested)
            return {"ok": True, "filter_result": res}

        self._cancel_requested = False
        self._progress = {"pages": 0, "fetched": 0, "selected": 0}
        accepted = self.win.submit_platform_query(_work, self._on_done)
        if not accepted:
            return
        self._running = True
        self._set_running(True)
        self._progress_timer.start()
        self._show_state("running")

    def _tick_progress(self):
        if not self._running:
            return
        # 保险：主窗口单飞槽位已清空（如 skipped 路径丢弃处理器）→ 复位不卡死
        try:
            lost = (not getattr(self.win, "_platform_query_pending", False)
                    and not self.win.platform_worker._busy)
        except Exception:
            lost = False
        if lost:
            self._running = False
            self._progress_timer.stop()
            self._set_running(False)
            self._show_state("error", "后台通道未返回结果（可能被其他查询占用后跳过），请重试。")
            return
        p = self._progress
        self._show_state("running",
                         f"第 {p['pages'] + 1} 页｜已读 {p['fetched']} 条｜当前命中 {p['selected']} 条")

    def request_cancel(self):
        if self._running and not self._cancel_requested:
            self._cancel_requested = True
            self.cancel_btn.setEnabled(False)
            self._show_state("running", "取消已请求，将在当前页返回后中断…")

    def _on_done(self, result):
        self._running = False
        self._progress_timer.stop()
        self._set_running(False)
        res = result.get("filter_result") if isinstance(result, dict) else None
        if isinstance(res, FilterResult):
            if res.canceled:
                self._show_state("canceled", res.summary_line())
            elif not res.ok:
                self._show_state("error", res.error_message)
            else:
                self._render(res)
        elif isinstance(result, dict) and result.get("ok") is False:
            self._show_state("error", str(result.get("message") or "后台查询失败"))
        else:
            self._show_state("error", "后台通道返回异常结构，请重试或查看日志。")

    def _set_running(self, running: bool):
        """拉取期间禁用表单与保存/拉取按钮，仅取消可用；结束恢复。"""
        for w in self._form_widgets + [self.save_btn]:
            w.setEnabled(not running)
        self.pull_btn.setEnabled(not running)
        self.cancel_btn.setEnabled(running)
        if not running and self.date_enable is not None:
            # 日期控件可用性回归复选框状态（避免恢复时全开）
            self.created_start.setEnabled(self.date_enable.isChecked())
            self.created_end.setEnabled(self.date_enable.isChecked())
            self.blacklist.setEnabled(self.blacklist_enabled.isChecked())

    def _close(self):
        if self._running:
            QMessageBox.information(self, "拉取进行中",
                                    "测试拉取尚未结束（只读请求，不写入任何数据）。\n"
                                    "可先「取消拉取」，完成后再关闭。")
            return
        self.accept()


__all__ = ["JobFilterDialog"]
