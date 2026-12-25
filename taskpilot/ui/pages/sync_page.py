"""平台数据同步页（TP-UI-001 §5.4；TP-API-001-R2 双平台增量）。

API Base URL / API Key（输入可见性切换，保存后默认掩码）/ 连接状态 /
自动同步开关 / 间隔 / 最近同步时间与结果 / 手动同步 / 同步日志。
安全：Key 不进普通日志（展示用 mask_api_key）；模拟模式文案明确标注「模拟同步」；
TP-API-001-R1：真实平台只读模式（hnwb.net OpenAPI）已接入，文案如实区分，
测试连接不伪造成功。
TP-API-001-R2（用户要求1/2/8）：平台切换（hnwb / sxjob）分别配置地址与 Key、
分别测试连接、分别查看同步结果与错误；手动同步双平台同轮串行执行、分平台展示，
一个平台故障不影响另一个平台。Key 落盘 Windows DPAPI 加密（fail closed），
加密不可用时整体拒绝保存并明确提示，不再明文回退。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QLineEdit, QCheckBox, QSpinBox, QFormLayout, QTableWidget, QHeaderView,
                               QTableWidgetItem, QMessageBox, QComboBox, QDialog, QTextEdit, QFrame,
                               QScrollArea, QGridLayout)
from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItemModel

from ...services.settings_service import MIN_SYNC_INTERVAL, MAX_SYNC_INTERVAL
from ...services.api_config_service import (mask_api_key, MODE_MOCK, MODE_REAL,
                                            PLATFORM_HNWB, PLATFORM_SXJOB, PLATFORM_LABELS)
from ..components.feedback import hint, empty_label, sync_table_empty, report_error
from ..components.page_header import PageHeader
from ..styles import theme


def _card_frame(title_text, body_spacing=10, body_margins=(16, 12, 16, 14)):
    frame = QFrame()
    frame.setObjectName("Card")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    header = QFrame()
    header.setObjectName("CardBlueHeader")
    header.setFixedHeight(38)
    hl = QHBoxLayout(header)
    hl.setContentsMargins(14, 0, 14, 0)
    title = QLabel(title_text)
    title.setObjectName("CardHeaderWhite")
    hl.addWidget(title)
    outer.addWidget(header)
    body = QWidget()
    body.setObjectName("CardBody")
    lay = QVBoxLayout(body)
    lay.setContentsMargins(*body_margins)
    lay.setSpacing(body_spacing)
    outer.addWidget(body, 1)
    return frame, lay


class SyncPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = PageHeader("平台数据同步", "外部平台 API 配置与同步 · 当前为模拟数据源（Mock），未连接外部平台")
        self.subtitle = header.subtitle_label
        layout.addWidget(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll_w = QWidget()
        grid = QGridLayout(scroll_w)
        grid.setContentsMargins(16, 12, 16, 8)
        grid.setHorizontalSpacing(theme.SPACING)
        grid.setVerticalSpacing(theme.SPACING)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        scroll.setWidget(scroll_w)
        layout.addWidget(scroll, 1)

        # 顶部提示（跨两列）
        grid.addWidget(hint("hnwb.net 支持模拟平台与真实平台只读模式；sxjob.net 仅真实只读（职位列表 /job/list）。"
                          "真实模式本阶段仅读取数据，不发送、不回写、不修改平台任务。"
                          "API Key 以密码形式显示、保存后掩码展示，不会写入日志；"
                          "本地存储使用 Windows DPAPI 加密（当前用户范围），加密不可用时拒绝保存并明确提示（不再明文回退）。", "warn"), 0, 0, 1, 2)

        # 左列：API 配置
        cfg_card, cfg_lay = _card_frame("API 配置")
        # TP-API-001-R2（用户要求1/2）：平台选择——两平台配置/连接状态/同步结果互相独立
        platform_row = QHBoxLayout()
        platform_row.addWidget(QLabel("平台"))
        self.platform_combo = QComboBox()
        self.platform_combo.addItem(PLATFORM_LABELS[PLATFORM_HNWB], PLATFORM_HNWB)
        self.platform_combo.addItem(PLATFORM_LABELS[PLATFORM_SXJOB], PLATFORM_SXJOB)
        self.platform_combo.setCurrentIndex(0)
        self.platform_combo.currentIndexChanged.connect(self._on_platform_changed)
        platform_row.addWidget(self.platform_combo)
        platform_row.addStretch(1)
        cfg_lay.addLayout(platform_row)
        # TP-API-001 §9 / R1：模式醒目标注（常驻，不可关闭；文案随模式切换）
        self.mock_banner = hint("当前连接的是 TaskPilot 本地模拟平台，不是真实业务平台。"
                                "模拟平台需独立启动（python -m mock_platform），通过真实 HTTP 请求同步；"
                                "未配置模拟地址时使用内置示例数据（Mock）。", "warn")
        cfg_lay.addWidget(self.mock_banner)
        form = QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setContentsMargins(0, 4, 0, 4)
        # TP-API-001 §9 / R1：API 模式选择——模拟平台与真实平台只读均可选
        # R2：sxjob 无模拟服务，选中 sxjob 时本行隐藏（固定真实只读语义）
        self.api_mode = QComboBox()
        mode_model = QStandardItemModel(self.api_mode)
        from PySide6.QtGui import QStandardItem
        mock_item = QStandardItem("模拟平台（本地 HTTP 模拟服务）")
        mock_item.setData(MODE_MOCK, Qt.UserRole)
        real_item = QStandardItem("真实平台（hnwb.net 只读，本阶段不发送）")
        real_item.setData(MODE_REAL, Qt.UserRole)
        real_item.setEnabled(True)
        mode_model.appendRow(mock_item)
        mode_model.appendRow(real_item)
        self.api_mode.setModel(mode_model)
        self.api_mode.setCurrentIndex(0)
        self._mode_row_label = QLabel("API 模式")
        form.addRow(self._mode_row_label, self.api_mode)
        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText("https://www.hnwb.net/openapi（真实平台）或模拟平台地址")
        form.addRow("API 服务地址", self.base_url)
        key_row = QHBoxLayout()
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setPlaceholderText("API Key（密码显示，不进日志）")
        self.key_toggle = QPushButton("显示")
        self.key_toggle.setProperty("btnKind", "secondary")
        self.key_toggle.setFixedWidth(64)
        self.key_toggle.clicked.connect(self.toggle_key_visibility)
        key_row.addWidget(self.api_key, 1)
        key_row.addWidget(self.key_toggle)
        form.addRow("API Key", key_row)
        self.key_mask_label = QLabel("未配置")
        self.key_mask_label.setObjectName("PageSubtitle")
        form.addRow("已保存 Key（掩码）", self.key_mask_label)
        self.auto_sync = QCheckBox("启用自动同步")
        self.interval = QSpinBox()
        self.interval.setRange(MIN_SYNC_INTERVAL, MAX_SYNC_INTERVAL)
        self.interval.setSuffix(" 秒")
        form.addRow("自动同步", self.auto_sync)
        form.addRow("同步间隔", self.interval)
        cfg_lay.addLayout(form)
        self.status_label = QLabel()
        self.status_label.setObjectName("HintInfo")
        self.status_label.setWordWrap(True)
        cfg_lay.addWidget(self.status_label)
        # 操作栏拆为两行，防止按钮过多挤压（D-003）
        bar1 = QHBoxLayout()
        self.save_btn = None
        self.sync_btn = None
        self.clear_btn = None
        self.refresh_btn = None
        for label, slot, kind in [("保存配置", self.save_config, None),
                                  ("测试连接", self.test_connection, "secondary"),
                                  ("手动同步（模拟）", self.manual_sync, None)]:
            b = QPushButton(label)
            if kind:
                b.setProperty("btnKind", kind)
            b.clicked.connect(slot)
            bar1.addWidget(b)
            if label == "保存配置":
                self.save_btn = b
            elif label == "手动同步（模拟）":
                self.sync_btn = b
        bar1.addStretch(1)
        cfg_lay.addLayout(bar1)
        bar2 = QHBoxLayout()
        for label, slot, kind in [("清空配置", self.clear_config, "danger"),
                                  ("刷新", self.refresh, "secondary")]:
            b = QPushButton(label)
            if kind:
                b.setProperty("btnKind", kind)
            b.clicked.connect(slot)
            bar2.addWidget(b)
            if label == "清空配置":
                self.clear_btn = b
            elif label == "刷新":
                self.refresh_btn = b
        self.auto_sync_button = win.auto_sync_button  # 既有暂停/恢复按钮移入本页
        self.auto_sync_button.setProperty("btnKind", "secondary")
        bar2.addWidget(self.auto_sync_button)
        # TP-API-001-R1：职位消息模板配置（集中管理，不硬编码在发送代码中）
        self.template_btn = QPushButton("职位消息模板…")
        self.template_btn.setProperty("btnKind", "secondary")
        self.template_btn.clicked.connect(self.edit_job_template)
        bar2.addWidget(self.template_btn)
        # TP-SXJOB-FILTER-001：职位筛选与测试拉取入口（仅 sxjob 平台可见）
        self.filter_btn = QPushButton("职位筛选与测试拉取…")
        self.filter_btn.setProperty("btnKind", "secondary")
        self.filter_btn.clicked.connect(self.open_job_filter)
        self.filter_btn.setVisible(self._platform() == PLATFORM_SXJOB)
        bar2.addWidget(self.filter_btn)
        bar2.addStretch(1)
        cfg_lay.addLayout(bar2)
        grid.addWidget(cfg_card, 1, 0, Qt.AlignTop)

        # 右列：同步日志
        log_card, log_lay = _card_frame("同步日志（外部状态变化与同步结果记录，来自数据库；不含 API Key）")
        self.log_table = QTableWidget(0, 6)
        self.log_table.setHorizontalHeaderLabels(["时间", "任务ID", "外部任务编号", "来源",
                                                  "状态变化", "原因/说明"])
        self.log_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.log_table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        log_lay.addWidget(self.log_table, 1)
        self.empty = empty_label("暂无同步日志：执行手动同步或等待自动同步后产生记录")
        log_lay.addWidget(self.empty)
        grid.addWidget(log_card, 1, 1, Qt.AlignTop)
        grid.setRowStretch(2, 1)

    # ---- TP-API-001-R2：平台切换（配置/状态/错误互相独立） ----
    def _platform(self):
        return self.platform_combo.currentData() or PLATFORM_HNWB

    def _cfg(self):
        """当前选中平台的配置服务（hnwb 即 win.api_config，旧调用零变化）。"""
        return self.win.api_configs[self._platform()]

    def _on_platform_changed(self, _index):
        self.refresh()

    def toggle_key_visibility(self):
        if self.api_key.echoMode() == QLineEdit.Password:
            self.api_key.setEchoMode(QLineEdit.Normal)
            self.key_toggle.setText("隐藏")
        else:
            self.api_key.setEchoMode(QLineEdit.Password)
            self.key_toggle.setText("显示")

    def refresh(self):
        try:
            platform = self._platform()
            config = self._cfg().get_config()
            is_sx = platform == PLATFORM_SXJOB
            # TP-SXJOB-FILTER-001：筛选入口仅 sxjob 平台可见
            if getattr(self, "filter_btn", None) is not None:
                self.filter_btn.setVisible(is_sx)
            # sxjob 无模拟服务：隐藏模式行（固定真实只读）；hnwb 行为与旧版一致
            self.api_mode.setVisible(not is_sx)
            self._mode_row_label.setVisible(not is_sx)
            if is_sx:
                self.base_url.setPlaceholderText("https://www.sxjob.net/openapi（OpenAPI 根地址，只读；"
                                                 "请勿填到 /job/list 等具体接口路径）")
                self.auto_sync.setChecked(bool(config.get("auto_sync_enabled", False)))
                self._apply_mode_texts(MODE_REAL, sxjob=True)
            else:
                self.base_url.setPlaceholderText("https://www.hnwb.net/openapi（真实平台）或模拟平台地址")
                # TP-API-001-R1：回填 API 模式（模拟/真实只读均可选；未配置切真实会被服务层拒绝）
                mode = config.get("api_mode", MODE_MOCK)
                idx = self.api_mode.findData(mode, Qt.UserRole)
                self.api_mode.setCurrentIndex(idx if idx >= 0 else 0)
                self._apply_mode_texts(mode)
                self.auto_sync.setChecked(bool(config.get("auto_sync_enabled", True)))
            self.base_url.setText(config.get("base_url") or "")
            self.api_key.setText(config.get("api_key") or "")
            self.api_key.setEchoMode(QLineEdit.Password)
            self.key_toggle.setText("显示")
            self.key_mask_label.setText(mask_api_key(config.get("api_key")) or "未配置")
            self.interval.setValue(self.win.settings.get_sync_interval())
            self.refresh_status()
        except Exception as exc:  # TP-UI-002-08：加载失败不崩溃
            report_error(self, "同步配置加载失败", exc)

    def _apply_mode_texts(self, mode, sxjob=False):
        """TP-API-001-R1 / R2：副标题/横幅/同步按钮文案随平台与模式如实切换（模拟≠真实只读）。"""
        if sxjob:
            self.subtitle.setText("外部平台 API 配置与同步 · sxjob.net 职位平台只读模式（仅 /job/list，本阶段不发送、不回写）")
            self.mock_banner.setText("sxjob.net 职位平台只读：当前密钥仅开放职位列表接口（GET /openapi/job/list），"
                                     "无任务/详情/群接口（不伪造数据）。职位任务导入后为暂停待配置状态："
                                     "平台不提供目标群与计划发送时间，需人工配置群映射与发送时间。"
                                     "启用前必须先保存 API 地址与 API Key；连接验证成功前不宣称已连通。")
            if self.sync_btn is not None:
                self.sync_btn.setText("手动同步（双平台）")
            return
        if mode == MODE_REAL:
            self.subtitle.setText("外部平台 API 配置与同步 · 真实平台只读模式（hnwb.net OpenAPI，本阶段不发送、不回写）")
            self.mock_banner.setText("当前为真实平台只读模式：仅通过 GET 读取 hnwb.net 的任务/群/职位数据，"
                                     "不创建、不修改、不删除、不回填、不发送。真实企微发送仍禁用（待发送安全验收）。"
                                     "启用前必须先保存 API 地址与 API Key；连接验证成功前不宣称已连通。")
            if self.sync_btn is not None:
                self.sync_btn.setText("手动同步（真实只读）")
        else:
            self.subtitle.setText("外部平台 API 配置与同步 · 当前为模拟数据源（Mock），未连接外部平台")
            self.mock_banner.setText("当前连接的是 TaskPilot 本地模拟平台，不是真实业务平台。"
                                     "模拟平台需独立启动（python -m mock_platform），通过真实 HTTP 请求同步；"
                                     "未配置模拟地址时使用内置示例数据（Mock）。")
            if self.sync_btn is not None:
                self.sync_btn.setText("手动同步（模拟）")

    def refresh_status(self):
        """只刷新连接状态/最近同步信息与日志（不动输入框）：
        后台同步完成时由 MainWindow 调用，避免打断用户正在编辑的配置。
        TP-UI-002-03：完整展示七项统计（获取/新增/重复/wxid不匹配/wxid为空/格式错误/失败）。
        TP-API-001-R1：连接状态与数据源描述按模式如实区分。
        TP-API-001-R2：按当前选中平台读取各自连接状态/同步结果/错误，另附其他平台最近一轮摘要。"""
        try:
            platform = self._platform()
            is_sx = platform == PLATFORM_SXJOB
            config = self._cfg().get_config()
            mode = MODE_REAL if is_sx else config.get("api_mode", MODE_MOCK)
            state = {"unconfigured": "未配置", "mock_only": "仅模拟（无真实接口资料）",
                     "real_configured": "真实平台已配置（只读，未验证连接）",
                     "connected_verified": "真实平台连接已验证（只读）"}.get(
                config.get("connection_state"), config.get("connection_state") or "未配置")
            result = config.get("last_sync_result")
            if isinstance(result, dict):
                # 旧版配置（0.1.6 四键）缺细分键时按 0 展示，不伪造数据
                source_tag = "真实只读" if mode == MODE_REAL else "模拟"
                result_text = (f"获取 {result.get('fetched', 0)} / 新增 {result.get('inserted', 0)} / "
                               f"变更 {result.get('updated', 0)} / "
                               f"重复 {result.get('duplicate_skipped', 0)} / "
                               f"wxid不匹配 {result.get('wxid_mismatch', 0)} / "
                               f"wxid为空 {result.get('wxid_empty', 0)} / "
                               f"格式错误 {result.get('format_error', 0)} / "
                               f"失败 {result.get('failed', 0)}"
                               f"（{source_tag}，合计跳过 {result.get('skipped', 0)}）")
                # R2 新统计：仅非零时追加展示（详情失败/暂不支持类型/暂停待配置入库）
                extras = []
                if result.get("skipped_detail_error"):
                    extras.append(f"详情失败 {result['skipped_detail_error']}")
                if result.get("skipped_unsupported_type"):
                    extras.append(f"暂不支持类型 {result['skipped_unsupported_type']}")
                if result.get("inserted_paused"):
                    extras.append(f"暂停待配置入库 {result['inserted_paused']}")
                if extras:
                    result_text += "；" + " / ".join(extras)
            else:
                result_text = "尚未同步"
            if is_sx:
                state_note = "sxjob.net 职位平台只读同步（仅 /job/list；连接验证以只读探测成功为准，不伪造成功）"
            elif mode == MODE_REAL:
                state_note = "真实平台只读同步（hnwb.net，仅读取；连接验证以只读探测成功为准，不伪造成功）"
            else:
                state_note = "当前为模拟数据同步，尚未连接真实外部平台，真实接口未接入"
            key_note = ""
            if config.get("key_decrypt_failed"):
                key_note = "\n密钥解密失败（可能更换了 Windows 用户或电脑）：请重新填写 API Key。"
            elif config.get("api_key") and not config.get("key_encrypted"):
                key_note = ("\n密钥为旧版本遗留的明文存储（R2 起保存已强制 DPAPI 加密，不再明文回退）："
                            "重新保存一次即可升级为加密。")
            text = (f"连接状态：{state}（{state_note}）\n"
                    f"最近同步时间：{config.get('last_sync_at') or '尚未同步'}\n"
                    f"最近同步结果：{result_text}\n"
                    f"最近同步错误：{config.get('last_sync_error') or '无'}{key_note}")
            # R2 用户要求2：同屏可见另一平台最近一轮摘要（各自独立，互不影响）
            other = PLATFORM_SXJOB if platform == PLATFORM_HNWB else PLATFORM_HNWB
            other_cfg = self.win.api_configs[other].get_config()
            other_result = other_cfg.get("last_sync_result")
            if isinstance(other_result, dict):
                other_text = (f"获取 {other_result.get('fetched', 0)} / 新增 {other_result.get('inserted', 0)} / "
                              f"失败 {other_result.get('failed', 0)}")
            else:
                other_text = "尚未同步"
            text += (f"\n另一平台 {PLATFORM_LABELS[other]}：{other_text}"
                     f"（错误：{other_cfg.get('last_sync_error') or '无'}）")
            self.status_label.setText(text)
            self._refresh_logs()
        except Exception as exc:
            report_error(self, "同步状态加载失败", exc)

    def _refresh_logs(self):
        logs = self.win.repo.list_sync_status_logs()[-100:]
        logs.reverse()  # 最新在前
        self.log_table.setRowCount(len(logs))
        for i, log in enumerate(logs):
            change = f"{log.get('from_status') or '-'} → {log.get('to_status') or '-'}（外部：{log['external_status']}）"
            values = [log["created_at"], log["task_id"], log.get("external_task_id") or "-",
                      log.get("source") or "-", change, log.get("reason") or ""]
            for j, v in enumerate(values):
                self.log_table.setItem(i, j, QTableWidgetItem(str(v if v is not None else "")))
        self.log_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.log_table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        for _c, _w in enumerate((165, 70, 150, 70, 230, 240)):
            self.log_table.setColumnWidth(_c, _w)
        sync_table_empty(self.log_table, self.empty, len(logs))

    def _set_actions_enabled(self, enabled: bool):
        """TP-UI-002-04 技术要求：防重复点击——操作期间禁用保存/同步/清空/刷新。"""
        for b in (self.save_btn, self.sync_btn, self.clear_btn, self.refresh_btn):
            if b is not None:
                b.setEnabled(enabled)

    def save_config(self):
        if self.save_btn is not None and not self.save_btn.isEnabled():
            return  # 上一次保存尚未结束，忽略重复点击
        self._set_actions_enabled(False)
        try:
            cfg = self._cfg()
            is_sx = self._platform() == PLATFORM_SXJOB
            # R2 fail closed：DPAPI 不可用时 save_config 抛 SecretStoreError → 整体拒绝，如实提示
            saved = cfg.save_config(self.base_url.text(), self.api_key.text())
            mode_error = None
            if not is_sx:
                # TP-API-001-R1：保存 API 模式（切真实须地址+Key 齐备，服务层校验拒绝并提示）
                try:
                    cfg.set_api_mode(self.api_mode.currentData(Qt.UserRole) or MODE_MOCK)
                except ValueError as exc:
                    mode_error = str(exc)  # 地址/Key 已保存，模式切换被拒绝：如实提示，不静默
            cfg.set_auto_sync_enabled(self.auto_sync.isChecked())
            self.win.settings.set_sync_interval(self.interval.value())
            self.win.apply_sync_settings()
            self.refresh()
            if saved.get("api_key") and saved.get("key_encrypted"):
                key_note = "API Key 已通过 Windows DPAPI 加密保存（仅当前 Windows 用户可解密）。"
            elif saved.get("api_key"):
                key_note = ("该 Key 为旧版本遗留的明文存储（R2 起保存已强制 DPAPI 加密）："
                            "请重新保存一次以升级为加密；界面掩码不等于加密。")
            elif is_sx:
                key_note = "尚未填写 API Key：sxjob 平台本轮同步将跳过（不回落模拟数据）。"
            else:
                key_note = "尚未填写 API Key：hnwb 同步使用内置模拟示例数据。"
            message = (f"{PLATFORM_LABELS[self._platform()]} API 配置已保存到本地（重启后保留），"
                       "Key 已掩码展示。\n") + key_note
            if mode_error:
                message += "\n模式切换未生效：" + mode_error
            QMessageBox.information(self, "配置已保存", message)
        except Exception as exc:
            report_error(self, "配置保存失败", exc)
        finally:
            self._set_actions_enabled(True)

    def clear_config(self):
        if QMessageBox.question(self, "确认清空",
                                f"确定清空 {PLATFORM_LABELS[self._platform()]} 的 API 地址与 API Key 吗？\n"
                                "（另一平台配置不受影响；自动同步开关与历史同步结果保留）",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._set_actions_enabled(False)
        try:
            self._cfg().clear_config()
            self.win.apply_sync_settings()
            self.refresh()
        except Exception as exc:
            report_error(self, "清空配置失败", exc)
        finally:
            self._set_actions_enabled(True)

    def test_connection(self):
        """TP-API-001 / R1 / R2：按当前平台与模式分发连接测试。

        - sxjob → 后台只读探测 sxjob.net /job/list?limit=1（无模拟服务，不伪造成功）；
        - hnwb 真实模式 → 后台只读探测 hnwb.net（成功才升级 connected_verified）；
        - hnwb 模拟模式且已保存地址+Key → 真实 HTTP 探测本地模拟平台（超时5秒）；
        - 其余保持旧行为（明确提示尚未配置真实接口，不伪造连接成功）。"""
        try:
            cfg = self._cfg()
            config = cfg.get_config()
            is_sx = self._platform() == PLATFORM_SXJOB
            mode = MODE_REAL if is_sx else config.get("api_mode", MODE_MOCK)
            if mode == MODE_REAL:
                if not config.get("base_url") or not config.get("api_key"):
                    result = cfg.test_real_connection()  # 未配置：不发请求
                    QMessageBox.information(self, "真实平台连接测试（只读）", result["message"])
                    return
                self.win.statusBar().showMessage(f"{PLATFORM_LABELS[self._platform()]} 只读连接探测进行中…")
                accepted = self.win.submit_platform_query(
                    cfg.test_real_connection, self._on_real_test_done)
                if not accepted:
                    return
            elif config.get("base_url") and config.get("api_key"):
                result = cfg.test_mock_connection()
                title = "模拟平台连接测试（真实 HTTP，非真实业务平台）"
                QMessageBox.information(self, title, result["message"])
            else:
                result = cfg.test_connection()
                title = "连接测试（未发起真实请求）"
                QMessageBox.information(self, title, result["message"])
        except Exception as exc:
            report_error(self, "连接测试失败", exc)

    def _on_real_test_done(self, result):
        """真实只读探测结果回调（GUI 线程）：如实展示，不伪造成功；标注平台来源。"""
        self.refresh_status()
        platform = result.get("platform") or self._platform()
        label = PLATFORM_LABELS.get(platform, platform)
        QMessageBox.information(self, f"真实平台连接测试（只读 · {label}）",
                                result.get("message") or "探测完成")

    def manual_sync(self):
        # 同步进行中（主窗口标记）时忽略重复点击；按钮禁用状态由主窗口统一维护
        # R2：手动同步触发双平台同轮串行执行（未配置平台自动跳过），结果分平台展示
        if getattr(self.win, "_manual_sync_pending", False):
            return
        self.win.manual_sync()

    # ---- TP-SXJOB-FILTER-001：职位筛选与测试拉取（环节一） ----
    def open_job_filter(self):
        """打开筛选弹窗（模态）。只读拉取经主窗口后台通道执行，
        本入口不导入任务、不推进游标、不触发任何发送。"""
        from ..dialogs.job_filter_dialog import JobFilterDialog
        try:
            dlg = JobFilterDialog(self.win, self)
            dlg.exec()
        except Exception as exc:
            report_error(self, "筛选弹窗打开失败", exc)

    # ---- TP-API-001-R1：职位消息模板配置 ----
    def edit_job_template(self):
        """模板集中管理：编辑→服务层校验（未知占位符拒绝）→保存重启保留。
        模板只影响生成的消息文本；真实企微发送仍禁用。"""
        from ...services.job_models import JobMessageBuilder, DEFAULT_JOB_MESSAGE_TEMPLATE
        builder = JobMessageBuilder(repo=self.win.repo)
        dlg = QDialog(self)
        dlg.setWindowTitle("职位消息模板（TP-API-001-R1）")
        dlg.resize(560, 460)
        lay = QVBoxLayout(dlg)
        lay.addWidget(hint("可用占位符：{name} 职位名称、{salary} 薪资、{location} 地点、"
                           "{description} 描述、{url} 详情链接、{job_id} 职位ID。\n"
                           "缺失字段自动标注“（未提供）”，不虚构内容；多职位按模板逐一生成后拼接。"
                           "模板仅用于生成消息文本，真实企微发送仍禁用。", "info"))
        editor = QTextEdit()
        editor.setPlainText(builder.get_template())
        lay.addWidget(editor, 1)
        btn_bar = QHBoxLayout()
        save_btn = QPushButton("保存模板")
        reset_btn = QPushButton("恢复默认模板")
        reset_btn.setProperty("btnKind", "secondary")
        cancel_btn = QPushButton("取消")
        cancel_btn.setProperty("btnKind", "secondary")
        btn_bar.addWidget(save_btn)
        btn_bar.addWidget(reset_btn)
        btn_bar.addStretch(1)
        btn_bar.addWidget(cancel_btn)
        lay.addLayout(btn_bar)

        def _save():
            try:
                builder.configure_template(editor.toPlainText())
            except ValueError as exc:
                QMessageBox.warning(dlg, "模板校验失败", str(exc))
                return
            QMessageBox.information(dlg, "模板已保存", "职位消息模板已保存（重启后保留）。")
            dlg.accept()

        def _reset():
            editor.setPlainText(DEFAULT_JOB_MESSAGE_TEMPLATE)

        save_btn.clicked.connect(_save)
        reset_btn.clicked.connect(_reset)
        cancel_btn.clicked.connect(dlg.reject)
        dlg.exec()
