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
                               QTableWidgetItem, QMessageBox, QAbstractItemView)

from ..components.feedback import hint, empty_label, sync_table_empty, report_error
from ..styles import theme

LOG_DISPLAY_LIMIT = 50  # 操作记录展示条数（服务层留存上限 200 条）


class GroupPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self._busy = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(theme.SPACING)
        title = QLabel("群配置管理")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("API 任务群配置 · 外部群名与实际企微群名严格区分")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)
        layout.addWidget(hint("外部平台原始群名称 ≠ TaskPilot 的 API 任务群配置 ≠ 实际企业微信群名称："
                              "导入时原始群名原样保留；只有本页明确维护的映射规则才会把外部群名"
                              "对应到实际企微群名，没有规则时程序不会自动把三者当作同一个群。"
                              "任务执行前仍必须通过本机节点 wxid 精确匹配。", "warn"))
        form = QFormLayout()
        self.group_name = QLineEdit()
        self.group_name.setPlaceholderText("默认 API 任务群名称（外部平台原始群名）")
        self.enabled = QCheckBox("启用任务群配置")
        form.addRow("外部平台任务群名称", self.group_name)
        form.addRow("启用状态", self.enabled)
        layout.addLayout(form)
        self.resolve_label = QLabel()
        self.resolve_label.setObjectName("HintInfo")
        self.resolve_label.setWordWrap(True)
        layout.addWidget(self.resolve_label)
        self.meta_label = QLabel()
        self.meta_label.setObjectName("PageSubtitle")
        layout.addWidget(self.meta_label)
        bar = QHBoxLayout()
        self.save_btn = QPushButton("保存配置")
        self.save_btn.clicked.connect(self.save)
        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.setProperty("btnKind", "secondary")
        self.refresh_btn.clicked.connect(self.refresh)
        bar.addWidget(self.save_btn)
        bar.addWidget(self.refresh_btn)
        bar.addStretch(1)
        layout.addLayout(bar)

        mt = QLabel("群映射关系（外部平台群名称 → 本机企微实际群名称）")
        mt.setObjectName("CardTitle")
        layout.addWidget(mt)
        edit_bar = QHBoxLayout()
        self.mapping_external = QLineEdit()
        self.mapping_external.setPlaceholderText("外部平台群名称（映射键）")
        self.mapping_actual = QLineEdit()
        self.mapping_actual.setPlaceholderText("实际企业微信群名称（映射值）")
        self.add_btn = QPushButton("新增映射")
        self.add_btn.clicked.connect(self.add_mapping)
        self.update_btn = QPushButton("修改选中映射")
        self.update_btn.setProperty("btnKind", "secondary")
        self.update_btn.clicked.connect(self.update_mapping)
        self.delete_btn = QPushButton("删除选中映射")
        self.delete_btn.setProperty("btnKind", "danger")
        self.delete_btn.clicked.connect(self.delete_mapping)
        edit_bar.addWidget(self.mapping_external, 2)
        edit_bar.addWidget(self.mapping_actual, 2)
        edit_bar.addWidget(self.add_btn)
        edit_bar.addWidget(self.update_btn)
        edit_bar.addWidget(self.delete_btn)
        layout.addLayout(edit_bar)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["外部平台群名称", "本机企微实际群名称", "映射状态"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.itemSelectionChanged.connect(self._on_mapping_selected)
        self.table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        layout.addWidget(self.table, 1)
        self.empty = empty_label("暂无映射规则：未确认映射前，外部群名不会被当作实际企微群名使用")
        layout.addWidget(self.empty)

        lt = QLabel("配置变更操作记录（最近 50 条，新→旧；默认群名/启停/映射增删改均记录）")
        lt.setObjectName("CardTitle")
        layout.addWidget(lt)
        self.log_table = QTableWidget(0, 5)
        self.log_table.setHorizontalHeaderLabels(["时间", "操作", "对象", "变更前", "变更后"])
        self.log_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.log_table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        layout.addWidget(self.log_table, 1)
        self.log_empty = empty_label("暂无配置变更记录")
        layout.addWidget(self.log_empty)

    # ---- 防重复点击：操作期间禁用全部动作按钮 ----
    def _action_buttons(self):
        return (self.save_btn, self.refresh_btn, self.add_btn, self.update_btn, self.delete_btn)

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
        except Exception as exc:  # TP-UI-002-08：加载失败不崩溃，统一反馈
            report_error(self, "群配置加载失败", exc)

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
