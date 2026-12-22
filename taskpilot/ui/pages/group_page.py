"""群配置管理页（TP-UI-001 §5.3）。

外部平台任务群名称与本机企微实际群名称分开保存；没有确认映射关系时，
不允许擅自认为两个名称相同（resolve_group 返回 unmapped 时明确提示）。
映射管理界面为后续阶段预留（本轮只读展示 mappings 结构）。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QLineEdit, QCheckBox, QFormLayout, QTableWidget, QHeaderView,
                               QTableWidgetItem, QMessageBox)

from ..components.feedback import hint, empty_label, sync_table_empty
from ..styles import theme


class GroupPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(theme.SPACING)
        title = QLabel("群配置管理")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("API 任务群配置 · 外部群名与实际企微群名严格区分")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)
        layout.addWidget(hint("外部平台原始群名称 ≠ 实际企业微信群名称：导入时原始群名原样保留。"
                              "没有明确映射规则时，程序不会自动把两者当作同一个名称。"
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
        save = QPushButton("保存配置")
        save.clicked.connect(self.save)
        refresh = QPushButton("刷新")
        refresh.setProperty("btnKind", "secondary")
        refresh.clicked.connect(self.refresh)
        bar.addWidget(save)
        bar.addWidget(refresh)
        bar.addStretch(1)
        layout.addLayout(bar)

        mt = QLabel("群映射关系（外部群名 → 本机企微实际群名；映射管理功能后续阶段实现，当前只读）")
        mt.setObjectName("CardTitle")
        layout.addWidget(mt)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["外部平台群名称", "本机企微实际群名称", "映射状态"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        layout.addWidget(self.table, 1)
        self.empty = empty_label("暂无映射规则：未确认映射前，外部群名不会被当作实际企微群名使用")
        layout.addWidget(self.empty)

    def refresh(self):
        config = self.win.task_group.get_config()
        self.group_name.setText(config.get("default_group_name") or "")
        self.enabled.setChecked(bool(config.get("enabled")))
        mapped, status = self.win.task_group.resolve_group(config.get("default_group_name") or "")
        status_text = {"mapped": "已有明确映射",
                       "unmapped": "映射规则缺失（安全处理：不自动等同实际企微群名）",
                       "disabled": "配置已停用"}.get(status, status)
        self.resolve_label.setText(f"当前映射状态：{status_text}\n映射结果：{mapped or '（无，保留外部原始群名）'}")
        self.meta_label.setText(f"修改时间：{config.get('updated_at') or '尚未修改'}    "
                                f"映射规则数：{len(config.get('mappings') or {})}（mapping_ready="
                                f"{'是' if config.get('mapping_ready') else '否，预留'}）")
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

    def save(self):
        self.win.task_group.set_group_name(self.group_name.text())
        self.win.task_group.set_enabled(self.enabled.isChecked())
        self.refresh()
        QMessageBox.information(self, "已保存", "API 任务群配置已保存（重启后保留，修改时间已记录）。")