"""群配置管理页（TP-UI-001 §5.3；0.1.7 TP-UI-002-04 接入真实服务）。

外部平台任务群名称与本机企微实际群名称分开保存；没有确认映射关系时，
不允许擅自认为两个名称相同（resolve_group 返回 unmapped 时明确提示）。

0.1.7 增量：
- 映射条目新增/修改/删除全部调用 TaskGroupService（UI 不直接改库）；
  删除前二次确认（默认"否"）；保存后从数据库重新加载验证。
- 配置变更操作记录展示（服务层 operation_log，含默认群名/启停/映射增删改）。
- 统一异常反馈（report_error）与防重复点击（操作期间禁用动作按钮）。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QLineEdit, QCheckBox, QFormLayout, QTableWidget, QHeaderView,
                               QTableWidgetItem, QMessageBox, QAbstractItemView, QComboBox, QFrame,
                               QScrollArea, QGridLayout)
from PySide6.QtCore import Qt

from ...services.api_config_service import PLATFORM_HNWB, PLATFORM_SXJOB, PLATFORM_LABELS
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


LOG_DISPLAY_LIMIT = 50  # 操作记录展示条数（服务层留存上限 200 条）


class GroupPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self._busy = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = PageHeader("群配置管理", "API 任务群配置 · 外部群名与实际企微群名严格区分")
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
        grid.addWidget(hint("外部平台原始群名称 ≠ TaskPilot 的 API 任务群配置 ≠ 实际企业微信群名称："
                          "导入时原始群名原样保留；只有本页明确维护的映射规则才会把外部群名"
                          "对应到实际企微群名，没有规则时程序不会自动把三者当作同一个群。"
                          "任务执行前仍必须通过本机节点 wxid 精确匹配。", "warn"), 0, 0, 1, 2)

        # 左列：基础配置
        cfg_card, cfg_lay = _card_frame("基础配置")
        form = QFormLayout()
        self.group_name = QLineEdit()
        self.group_name.setPlaceholderText("默认 API 任务群名称（外部平台原始群名）")
        self.enabled = QCheckBox("启用任务群配置")
        form.addRow("外部平台任务群名称", self.group_name)
        form.addRow("启用状态", self.enabled)
        cfg_lay.addLayout(form)
        self.resolve_label = QLabel()
        self.resolve_label.setObjectName("HintInfo")
        self.resolve_label.setWordWrap(True)
        cfg_lay.addWidget(self.resolve_label)
        self.meta_label = QLabel()
        self.meta_label.setObjectName("PageSubtitle")
        cfg_lay.addWidget(self.meta_label)
        bar = QHBoxLayout()
        self.save_btn = QPushButton("保存配置")
        self.save_btn.clicked.connect(self.save)
        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setProperty("btnKind", "secondary")
        self.refresh_btn.clicked.connect(self.refresh)
        bar.addWidget(self.save_btn)
        bar.addWidget(self.refresh_btn)
        bar.addStretch(1)
        cfg_lay.addLayout(bar)
        grid.addWidget(cfg_card, 1, 0, Qt.AlignTop)

        # 右列：群映射关系
        mt_card, mt_lay = _card_frame("群映射关系（外部平台群名称 → 本机企微实际群名称）")
        # 输入行：两个输入框 + 新增按钮
        edit_row1 = QHBoxLayout()
        self.mapping_external = QLineEdit()
        self.mapping_external.setPlaceholderText("外部平台群名称（映射键）")
        self.mapping_actual = QLineEdit()
        self.mapping_actual.setPlaceholderText("实际企业微信群名称（映射值）")
        self.add_btn = QPushButton("新增映射")
        self.add_btn.clicked.connect(self.add_mapping)
        edit_row1.addWidget(self.mapping_external, 2)
        edit_row1.addWidget(self.mapping_actual, 2)
        edit_row1.addWidget(self.add_btn)
        mt_lay.addLayout(edit_row1)
        # 操作行：修改/删除按钮
        edit_row2 = QHBoxLayout()
        self.update_btn = QPushButton("修改选中映射")
        self.update_btn.setProperty("btnKind", "secondary")
        self.update_btn.clicked.connect(self.update_mapping)
        self.delete_btn = QPushButton("删除选中映射")
        self.delete_btn.setProperty("btnKind", "danger")
        self.delete_btn.clicked.connect(self.delete_mapping)
        edit_row2.addWidget(self.update_btn)
        edit_row2.addWidget(self.delete_btn)
        edit_row2.addStretch(1)
        mt_lay.addLayout(edit_row2)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["外部平台群名称", "本机企微实际群名称", "映射状态"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.itemSelectionChanged.connect(self._on_mapping_selected)
        self.table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        self.table.setMinimumHeight(160)
        mt_lay.addWidget(self.table, 1)
        self.empty = empty_label("暂无映射规则：未确认映射前，外部群名不会被当作实际企微群名使用")
        mt_lay.addWidget(self.empty)
        grid.addWidget(mt_card, 1, 1, Qt.AlignTop)

        # ---- TP-API-001-R1：外部群标识映射（chat_id → 实际企微群名） ----
        ext_title = QLabel("外部群标识映射（chat_id / to_wxids → 本机企微实际群名称，TP-API-001-R1）")
        ext_title.setObjectName("PageSubtitle")
        grid.addWidget(ext_title, 2, 0, 1, 2)
        grid.addWidget(hint("真实平台任务的目标群标识（to_wxids 中的 chat_id）与本机企微群标识"
                              "不是同一体系，不能直接认定相同：只有在本区人工确认的映射才会生效，"
                              "没有映射时一律按未映射处理，绝不自动关联。外部群列表仅真实平台提供"
                              "（只读拉取），模拟平台无此接口、不伪造数据。"
                              "TP-API-001-R2：hnwb 与 sxjob 两平台的映射分别保存、不能混用；"
                              "sxjob 当前仅开放职位列表接口，无外部群列表/标签接口（不伪造数据），"
                              "可先按任务中记录的 chat_id 人工建立映射备用。", "info"), 3, 0, 1, 2)
        # R2 用户要求7：两平台外部群标识映射分别建立（独立存储键）
        ext_platform_row = QHBoxLayout()
        ext_platform_row.addWidget(QLabel("映射所属平台"))
        self.ext_platform_combo = QComboBox()
        self.ext_platform_combo.addItem(PLATFORM_LABELS[PLATFORM_HNWB], PLATFORM_HNWB)
        self.ext_platform_combo.addItem(PLATFORM_LABELS[PLATFORM_SXJOB], PLATFORM_SXJOB)
        self.ext_platform_combo.setCurrentIndex(0)
        self.ext_platform_combo.currentIndexChanged.connect(self._on_ext_platform_changed)
        ext_platform_row.addWidget(self.ext_platform_combo)
        ext_platform_row.addStretch(1)
        grid.addLayout(ext_platform_row, 4, 0, 1, 2)
        ext_bar = QHBoxLayout()
        self.ext_fetch_btn = QPushButton("刷新外部群列表（只读）")
        self.ext_fetch_btn.clicked.connect(self.fetch_external_groups)
        self.ext_label_btn = QPushButton("刷新群标签（只读）")
        self.ext_label_btn.setProperty("btnKind", "secondary")
        self.ext_label_btn.clicked.connect(self.fetch_external_labels)
        self.ext_cached_label = QLabel()
        self.ext_cached_label.setObjectName("PageSubtitle")
        ext_bar.addWidget(self.ext_fetch_btn)
        ext_bar.addWidget(self.ext_label_btn)
        ext_bar.addWidget(self.ext_cached_label, 1)
        grid.addLayout(ext_bar, 5, 0, 1, 2)
        self.ext_labels_label = QLabel()
        self.ext_labels_label.setObjectName("HintInfo")
        self.ext_labels_label.setWordWrap(True)
        grid.addWidget(self.ext_labels_label, 6, 0, 1, 2)
        ext_edit_bar = QHBoxLayout()
        self.ext_mapping_chat = QLineEdit()
        self.ext_mapping_chat.setPlaceholderText("外部群标识 chat_id（映射键，可从下表选中回填）")
        self.ext_mapping_actual = QLineEdit()
        self.ext_mapping_actual.setPlaceholderText("本机企微实际群名称（映射值，人工确认）")
        self.ext_add_btn = QPushButton("建立/覆盖映射")
        self.ext_add_btn.clicked.connect(self.add_ext_mapping)
        self.ext_del_btn = QPushButton("解除选中映射")
        self.ext_del_btn.setProperty("btnKind", "danger")
        self.ext_del_btn.clicked.connect(self.delete_ext_mapping)
        ext_edit_bar.addWidget(self.ext_mapping_chat, 2)
        ext_edit_bar.addWidget(self.ext_mapping_actual, 2)
        ext_edit_bar.addWidget(self.ext_add_btn)
        ext_edit_bar.addWidget(self.ext_del_btn)
        grid.addLayout(ext_edit_bar, 7, 0, 1, 2)
        self.ext_table = QTableWidget(0, 7)
        self.ext_table.setHorizontalHeaderLabels(
            ["chat_id", "外部群名称", "群主", "人数", "标签", "映射状态", "映射结果（实际企微群名）"])
        self.ext_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.ext_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.ext_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.ext_table.itemSelectionChanged.connect(self._on_ext_selected)
        self.ext_table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        self.ext_table.setMinimumHeight(150)
        grid.addWidget(self.ext_table, 8, 0, 1, 2)
        self.ext_empty = empty_label("尚未拉取外部群列表：切换到真实平台并保存配置后，点击「刷新外部群列表（只读）」")
        grid.addWidget(self.ext_empty, 9, 0, 1, 2)

        lt = QLabel("配置变更操作记录（最近 50 条，新→旧；默认群名/启停/映射增删改均记录）")
        lt.setObjectName("PageSubtitle")
        grid.addWidget(lt, 10, 0, 1, 2)
        self.log_table = QTableWidget(0, 5)
        self.log_table.setHorizontalHeaderLabels(["时间", "操作", "对象", "变更前", "变更后"])
        self.log_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.log_table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        self.log_table.setMinimumHeight(120)
        grid.addWidget(self.log_table, 11, 0, 1, 2)
        self.log_empty = empty_label("暂无配置变更记录")
        grid.addWidget(self.log_empty, 12, 0, 1, 2)
        grid.setRowStretch(13, 1)

    # ---- 防重复点击：操作期间禁用全部动作按钮 ----
    def _action_buttons(self):
        return (self.save_btn, self.refresh_btn, self.add_btn, self.update_btn, self.delete_btn,
                self.ext_fetch_btn, self.ext_label_btn, self.ext_add_btn, self.ext_del_btn)

    def _acquire(self) -> bool:
        if self._busy:
            return False
        self._busy = True
        for b in self._action_buttons():
            b.setEnabled(False)
        return True

    def _release(self):
        self._busy = False
        for b in self._action_buttons():
            b.setEnabled(True)

    def _on_mapping_selected(self):
        row = self.table.currentRow()
        if row < 0:
            return
        ext = self.table.item(row, 0)
        act = self.table.item(row, 1)
        self.mapping_external.setText(ext.text() if ext else "")
        self.mapping_actual.setText(act.text() if act else "")

    def _selected_external(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.text() if item else None

    def refresh(self):
        try:
            config = self.win.task_group.get_config()
            self.group_name.setText(config.get("default_group_name") or "")
            self.enabled.setChecked(bool(config.get("enabled")))
            mapped, status = self.win.task_group.resolve_group(config.get("default_group_name") or "")
            status_text = {"mapped": "已有明确映射",
                           "unmapped": "映射规则缺失（安全处理：不自动等同实际企微群名）",
                           "disabled": "配置已停用"}.get(status, status)
            self.resolve_label.setText(f"当前映射状态：{status_text}\n映射结果：{mapped or '（无，保留外部原始群名）'}")
            self.meta_label.setText(f"修改时间：{config.get('updated_at') or '尚未修改'}    "
                                    f"映射规则数：{len(config.get('mappings') or {})}")
            mappings = config.get("mappings") or {}
            self.table.setRowCount(len(mappings))
            for i, (external, actual) in enumerate(mappings.items()):
                for j, v in enumerate([external, actual, "已确认映射"]):
                    self.table.setItem(i, j, QTableWidgetItem(str(v)))
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            self.table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
            for _c, _w in enumerate((260, 260, 140)):
                self.table.setColumnWidth(_c, _w)
            sync_table_empty(self.table, self.empty, len(mappings))
            logs = (self.win.task_group.operation_log() or [])[-LOG_DISPLAY_LIMIT:]
            logs = list(reversed(logs))
            self.log_table.setRowCount(len(logs))
            for i, entry in enumerate(logs):
                values = [entry.get("time") or "", entry.get("operation") or "",
                          entry.get("target") or "", entry.get("from_value") or "",
                          entry.get("to_value") or ""]
                for j, v in enumerate(values):
                    self.log_table.setItem(i, j, QTableWidgetItem(str(v)))
            self.log_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            for _c, _w in enumerate((150, 110, 200, 200, 200)):
                self.log_table.setColumnWidth(_c, _w)
            sync_table_empty(self.log_table, self.log_empty, len(logs))
            self._refresh_external()
        except Exception as exc:  # TP-UI-002-08：加载失败不崩溃，统一反馈
            report_error(self, "群配置加载失败", exc)

    # ---- TP-API-001-R1 / R2：外部群标识映射（chat_id → 实际企微群名，按平台隔离） ----
    def _ext_platform(self):
        return self.ext_platform_combo.currentData() or PLATFORM_HNWB

    def _ext_service(self):
        """当前所选平台的群映射服务（hnwb 即 win.group_mapping，旧调用零变化）。"""
        return self.win.group_mappings[self._ext_platform()]

    def _on_ext_platform_changed(self, _index):
        self._refresh_external()

    def _real_client_or_none(self):
        """真实平台只读客户端；未切换真实模式或配置不齐时返回 None 并提示。
        R2：sxjob 仅职位列表接口，无外部群列表/标签接口——如实提示，不伪造数据。"""
        if self._ext_platform() == PLATFORM_SXJOB:
            QMessageBox.information(
                self, "外部群列表",
                "sxjob.net 当前密钥仅开放职位列表接口（/openapi/job/list），"
                "无外部群列表/群标签接口（不伪造数据）。\n"
                "如需为 sxjob 任务建立群映射，可按任务详情中记录的外部群标识人工填写。")
            return None
        config = self.win.api_configs[PLATFORM_HNWB].get_config()
        if config.get("api_mode") != "real" or not config.get("base_url") or not config.get("api_key"):
            QMessageBox.information(
                self, "外部群列表",
                "外部群列表/群标签仅真实平台提供（只读）。\n"
                "请先在「平台数据同步」页切换到真实平台并保存 API 地址与 API Key。\n"
                "模拟平台无此接口，不伪造外部群数据。")
            return None
        from ...adapters.real_api_adapter import HnwbReadonlyClient
        return HnwbReadonlyClient(config["base_url"], config["api_key"], timeout=10.0)

    def fetch_external_groups(self):
        client = self._real_client_or_none()
        if client is None:
            return
        if self.win.submit_platform_query(client.group_list, self._on_ext_groups_done):
            self.win.statusBar().showMessage("正在只读拉取外部群列表…")

    def fetch_external_labels(self):
        client = self._real_client_or_none()
        if client is None:
            return
        if self.win.submit_platform_query(client.group_label_list, self._on_ext_labels_done):
            self.win.statusBar().showMessage("正在只读拉取群标签…")

    def _on_ext_groups_done(self, result):
        if not result.get("ok", True):
            QMessageBox.warning(self, "外部群列表拉取失败",
                                result.get("message") or "只读拉取失败（详见同步错误信息）")
            return
        # HnwbReadonlyClient 成功时直接返回原始响应 dict（失败经 failed 信号走 ok=False 分支）
        outcome = self._ext_service().cache_groups(result)
        if not outcome.get("ok"):
            QMessageBox.warning(self, "外部群列表缓存失败", "\n".join(outcome.get("errors") or ["响应结构不符"]))
            return
        self.refresh()
        QMessageBox.information(self, "外部群列表（只读）",
                                f"已缓存 {outcome.get('count', 0)} 个外部群（{outcome.get('cached_at')}）。\n"
                                "映射仍需人工确认：未建立映射的 chat_id 不会被自动关联到本机企微群。")

    def _on_ext_labels_done(self, result):
        if not result.get("ok", True):
            QMessageBox.warning(self, "群标签拉取失败",
                                result.get("message") or "只读拉取失败（详见同步错误信息）")
            return
        outcome = self._ext_service().cache_labels(result)
        if not outcome.get("ok"):
            QMessageBox.warning(self, "群标签缓存失败", "\n".join(outcome.get("errors") or ["响应结构不符"]))
            return
        self.refresh()
        self.win.statusBar().showMessage(f"群标签已缓存：{outcome.get('count', 0)} 个（只读）")

    def _refresh_external(self):
        service = self._ext_service()
        config = service.get_config()
        groups = config.get("groups") or []
        labels = config.get("labels") or []
        mappings = config.get("mappings") or {}
        self.ext_cached_label.setText(
            f"外部群缓存时间：{config.get('cached_at') or '尚未拉取'}    "
            f"外部群数：{len(groups)}    已确认映射数：{len(mappings)}")
        self.ext_labels_label.setText(
            "群标签缓存：" + ("、".join(f"{one.get('name') or one.get('id')}" for one in labels)
                              if labels else "尚未拉取（点击「刷新群标签（只读）」）"))
        self.ext_table.setRowCount(len(groups))
        for i, one in enumerate(groups):
            cid = str(one.get("chat_id") or "")
            mapped, status = service.resolve_chat_id(cid)
            # R3 §2：群主属个人敏感字段，缓存已剔除，界面统一显示脱敏占位
            values = [cid, one.get("name") or "", "已脱敏",
                      "" if one.get("total") is None else str(one.get("total")),
                      "、".join(one.get("labels") or []),
                      "已确认映射" if status == "mapped" else "未映射（不自动关联）",
                      mapped or ""]
            for j, v in enumerate(values):
                self.ext_table.setItem(i, j, QTableWidgetItem(str(v)))
        self.ext_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.ext_table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        for _c, _w in enumerate((200, 200, 120, 60, 140, 150, 200)):
            self.ext_table.setColumnWidth(_c, _w)
        sync_table_empty(self.ext_table, self.ext_empty, len(groups))

    def _on_ext_selected(self):
        row = self.ext_table.currentRow()
        if row < 0:
            return
        cid = self.ext_table.item(row, 0)
        mapped = self.ext_table.item(row, 6)
        self.ext_mapping_chat.setText(cid.text() if cid else "")
        self.ext_mapping_actual.setText(mapped.text() if mapped else "")

    def _selected_ext_chat_id(self):
        row = self.ext_table.currentRow()
        if row < 0:
            return None
        item = self.ext_table.item(row, 0)
        return item.text() if item else None

    def add_ext_mapping(self):
        if not self._acquire():
            return
        try:
            self._ext_service().set_mapping(self.ext_mapping_chat.text(), self.ext_mapping_actual.text())
            self.ext_mapping_chat.clear()
            self.ext_mapping_actual.clear()
            self.refresh()
        except Exception as exc:
            report_error(self, "外部群映射保存失败", exc)
        finally:
            self._release()

    def delete_ext_mapping(self):
        cid = self._selected_ext_chat_id() or self.ext_mapping_chat.text().strip()
        if not cid:
            QMessageBox.warning(self, "解除映射", "请先在外部群表中选中一行（或在输入框填写 chat_id）。")
            return
        answer = QMessageBox.question(
            self, "解除映射二次确认",
            f"确认解除外部群标识「{cid}」的映射？\n"
            f"解除后该 chat_id 将按未映射处理，程序不会自动把它当作本机企微群。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        if not self._acquire():
            return
        try:
            self._ext_service().remove_mapping(cid)
            self.ext_mapping_chat.clear()
            self.ext_mapping_actual.clear()
            self.refresh()
        except Exception as exc:
            report_error(self, "解除外部群映射失败", exc)
        finally:
            self._release()

    def save(self):
        if not self._acquire():
            return
        try:
            self.win.task_group.set_group_name(self.group_name.text())
            self.win.task_group.set_enabled(self.enabled.isChecked())
            self.refresh()  # 保存后从数据库重新加载验证
            QMessageBox.information(self, "已保存", "API 任务群配置已保存（重启后保留，修改时间与操作记录已写入）。")
        except Exception as exc:
            report_error(self, "群配置保存失败", exc)
        finally:
            self._release()

    def add_mapping(self):
        if not self._acquire():
            return
        try:
            self.win.task_group.add_mapping(self.mapping_external.text(), self.mapping_actual.text())
            self.mapping_external.clear()
            self.mapping_actual.clear()
            self.refresh()
        except Exception as exc:
            report_error(self, "新增映射失败", exc)
        finally:
            self._release()

    def update_mapping(self):
        external = self._selected_external() or self.mapping_external.text().strip()
        if not external:
            QMessageBox.warning(self, "修改映射", "请先在映射表中选中一条规则（或在输入框填写外部平台群名称）。")
            return
        if not self._acquire():
            return
        try:
            self.win.task_group.update_mapping(external, self.mapping_actual.text())
            self.refresh()
        except Exception as exc:
            report_error(self, "修改映射失败", exc)
        finally:
            self._release()

    def delete_mapping(self):
        external = self._selected_external()
        if not external:
            QMessageBox.warning(self, "删除映射", "请先在映射表中选中要删除的规则。")
            return
        answer = QMessageBox.question(
            self, "删除映射二次确认",
            f"确认删除外部群名「{external}」的映射规则？\n"
            f"删除后该外部群名将不再有明确映射，程序不会自动把它当作实际企微群名。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        if not self._acquire():
            return
        try:
            self.win.task_group.remove_mapping(external)
            self.mapping_external.clear()
            self.mapping_actual.clear()
            self.refresh()
        except Exception as exc:
            report_error(self, "删除映射失败", exc)
        finally:
            self._release()
