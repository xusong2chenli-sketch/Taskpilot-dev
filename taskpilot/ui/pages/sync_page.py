"""平台数据同步页（TP-UI-001 §5.4）。

API Base URL / API Key（输入可见性切换，保存后默认掩码）/ 连接状态 /
自动同步开关 / 间隔 / 最近同步时间与结果 / 手动同步 / 同步日志。
安全：Key 不进普通日志（展示用 mask_api_key）；无真实 API 文档只用 Mock，
所有同步文案明确标注「模拟同步」；测试连接不伪造成功。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QLineEdit, QCheckBox, QSpinBox, QFormLayout, QTableWidget, QHeaderView,
                               QTableWidgetItem, QMessageBox)

from ...services.settings_service import MIN_SYNC_INTERVAL, MAX_SYNC_INTERVAL
from ...services.api_config_service import mask_api_key
from ..components.feedback import hint, empty_label, sync_table_empty
from ..styles import theme


class SyncPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(theme.SPACING)
        title = QLabel("平台数据同步")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("外部平台 API 配置与同步 · 当前为模拟数据源（Mock），未连接外部平台")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)
        layout.addWidget(hint("当前未获得外部平台正式 API 文档：同步使用模拟数据源验证流程，不发起真实请求。"
                              "API Key 以密码形式显示、保存后掩码展示，不会写入日志；"
                              "本地存储加密尚未实现（明文保存，请勿在共用电脑填写真实密钥）。", "warn"))
        form = QFormLayout()
        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText("https://平台地址（待正式 API 文档确定）")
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
        self.auto_sync = QCheckBox("启用自动同步（模拟数据源）")
        self.interval = QSpinBox()
        self.interval.setRange(MIN_SYNC_INTERVAL, MAX_SYNC_INTERVAL)
        self.interval.setSuffix(" 秒")
        form.addRow("自动同步", self.auto_sync)
        form.addRow("同步间隔", self.interval)
        layout.addLayout(form)
        self.status_label = QLabel()
        self.status_label.setObjectName("HintInfo")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        bar = QHBoxLayout()
        for label, slot, kind in [("保存配置", self.save_config, None),
                                  ("测试连接", self.test_connection, "secondary"),
                                  ("手动同步（模拟）", self.manual_sync, None),
                                  ("清空配置", self.clear_config, "danger"),
                                  ("刷新", self.refresh, "secondary")]:
            b = QPushButton(label)
            if kind:
                b.setProperty("btnKind", kind)
            b.clicked.connect(slot)
            bar.addWidget(b)
        self.auto_sync_button = win.auto_sync_button  # 既有暂停/恢复按钮移入本页
        self.auto_sync_button.setProperty("btnKind", "secondary")
        bar.addWidget(self.auto_sync_button)
        bar.addStretch(1)
        layout.addLayout(bar)

        lt = QLabel("同步日志（外部状态变化与同步结果记录，来自数据库；不含 API Key）")
        lt.setObjectName("CardTitle")
        layout.addWidget(lt)
        self.log_table = QTableWidget(0, 6)
        self.log_table.setHorizontalHeaderLabels(["时间", "任务ID", "外部任务编号", "来源",
                                                  "状态变化", "原因/说明"])
        self.log_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.log_table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        layout.addWidget(self.log_table, 1)
        self.empty = empty_label("暂无同步日志：执行手动同步或等待自动同步后产生记录")
        layout.addWidget(self.empty)

    def toggle_key_visibility(self):
        if self.api_key.echoMode() == QLineEdit.Password:
            self.api_key.setEchoMode(QLineEdit.Normal)
            self.key_toggle.setText("隐藏")
        else:
            self.api_key.setEchoMode(QLineEdit.Password)
            self.key_toggle.setText("显示")

    def refresh(self):
        config = self.win.api_config.get_config()
        self.base_url.setText(config.get("base_url") or "")
        self.api_key.setText(config.get("api_key") or "")
        self.api_key.setEchoMode(QLineEdit.Password)
        self.key_toggle.setText("显示")
        self.key_mask_label.setText(mask_api_key(config.get("api_key")) or "未配置")
        self.auto_sync.setChecked(bool(config.get("auto_sync_enabled", True)))
        self.interval.setValue(self.win.settings.get_sync_interval())
        self.refresh_status()

    def refresh_status(self):
        """只刷新连接状态/最近同步信息与日志（不动输入框）：
        后台同步完成时由 MainWindow 调用，避免打断用户正在编辑的配置。"""
        config = self.win.api_config.get_config()
        state = {"unconfigured": "未配置", "mock_only": "仅模拟（无真实接口资料）"}.get(
            config.get("connection_state"), config.get("connection_state") or "未配置")
        result = config.get("last_sync_result")
        result_text = (f"新增 {result.get('inserted', 0)} / 跳过 {result.get('skipped', 0)} / "
                       f"失败 {result.get('failed', 0)}（模拟）"
                       if isinstance(result, dict) else "尚未同步")
        self.status_label.setText(
            f"连接状态：{state}（当前仅模拟数据源，真实接口未接入）\n"
            f"最近同步时间：{config.get('last_sync_at') or '尚未同步'}\n"
            f"最近同步结果：{result_text}\n"
            f"最近同步错误：{config.get('last_sync_error') or '无'}")
        self._refresh_logs()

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

    def save_config(self):
        try:
            self.win.api_config.save_config(self.base_url.text(), self.api_key.text())
            self.win.api_config.set_auto_sync_enabled(self.auto_sync.isChecked())
            self.win.settings.set_sync_interval(self.interval.value())
            self.win.apply_sync_settings()
            self.refresh()
            QMessageBox.information(self, "配置已保存",
                                    "API 配置已保存到本地（重启后保留），Key 已掩码展示。\n"
                                    "提醒：当前无真实接口资料，同步仍为模拟数据源；密钥存储加密尚未实现。")
        except Exception as e:
            QMessageBox.warning(self, "无法保存", str(e))

    def clear_config(self):
        if QMessageBox.question(self, "确认清空",
                                "确定清空 API 地址与 API Key 吗？\n（自动同步开关与历史同步结果保留）",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.win.api_config.clear_config()
        self.refresh()

    def test_connection(self):
        result = self.win.api_config.test_connection()
        QMessageBox.information(self, "连接测试（未发起真实请求）", result["message"])

    def manual_sync(self):
        self.win.manual_sync()