"""系统设置页（TP-UI-001 §5.9）。

真实可用：最小化到托盘开关、关闭窗口行为（退出/最小化到托盘）、同步与重试设置、
日志查看、数据库状态、软件版本。未实现项（开机启动/检查更新）禁用并明确说明。
设置持久化到 app_settings（ui_settings 单键 JSON），重启保留。
"""
import json

from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QCheckBox, QComboBox, QFormLayout, QFrame, QDialog,
                               QTextEdit, QMessageBox)

from ...config import APP_VERSION, DATA_DIR
from ...migrations import SCHEMA_VERSION
from ..components.feedback import hint
from ..components.page_header import PageHeader
from ..styles import theme


def _card_frame(title_text):
    frame = QFrame()
    frame.setObjectName("Card")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    header = QFrame()
    header.setObjectName("CardBlueHeader")
    header.setFixedHeight(36)
    hl = QHBoxLayout(header)
    hl.setContentsMargins(14, 0, 14, 0)
    title = QLabel(title_text)
    title.setObjectName("CardHeaderWhite")
    hl.addWidget(title)
    outer.addWidget(header)
    body = QWidget()
    body.setObjectName("CardBody")
    lay = QVBoxLayout(body)
    lay.setContentsMargins(12, 10, 12, 10)
    lay.setSpacing(6)
    outer.addWidget(body, 1)
    return frame, lay


UI_SETTINGS_KEY = "ui_settings"
# 默认 exit：关闭即走既有安全关闭流程（等待后台收尾，不强制终止）；
# 用户可在本页改为 ask（询问）或 tray（最小化到托盘），持久化后重启保留。
UI_SETTINGS_DEFAULT = {"minimize_to_tray": True, "close_action": "exit"}  # ask/exit/tray


def load_ui_settings(repo) -> dict:
    data = dict(UI_SETTINGS_DEFAULT)
    raw = repo.get_setting(UI_SETTINGS_KEY)
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                data.update(parsed)
        except (ValueError, TypeError):
            pass
    return data


def save_ui_settings(repo, data: dict) -> None:
    repo.set_setting(UI_SETTINGS_KEY, json.dumps(data, ensure_ascii=False))


class LogViewDialog(QDialog):
    """日志查看：读取数据目录 logs/taskpilot.log 尾部（日志不含消息正文与凭据）。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("运行日志（尾部 200 行）")
        self.resize(860, 520)
        layout = QVBoxLayout(self)
        log_path = DATA_DIR / "logs" / "taskpilot.log"
        layout.addWidget(hint(f"日志文件：{log_path}\n日志只记录诊断信息，不含消息正文、API Key 等敏感内容。", "info"))
        text = QTextEdit()
        text.setReadOnly(True)
        try:
            content = log_path.read_text(encoding="utf-8", errors="replace")
            lines = content.splitlines()
            text.setPlainText("\n".join(lines[-200:]) or "（日志为空）")
        except OSError as e:
            text.setPlainText(f"日志文件暂不可读：{e}")
        layout.addWidget(text, 1)
        close = QPushButton("关闭")
        close.clicked.connect(self.accept)
        layout.addWidget(close)


class SettingsPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 8)
        layout.setSpacing(theme.SPACING)
        header = PageHeader("系统设置", "窗口行为 · 同步与重试 · 日志与数据库状态")
        layout.addWidget(header)

        # 窗口行为设置卡片
        card1, card1_lay = _card_frame("窗口行为设置")
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        self.startup_check = QCheckBox("开机启动（尚未实现，禁用）")
        self.startup_check.setEnabled(False)
        self.startup_check.setToolTip("开机自启动将在后续阶段实现（需要注册表/启动项写入，本轮不开发）")
        form.addRow("开机启动", self.startup_check)
        self.tray_check = QCheckBox("允许最小化到系统托盘")
        form.addRow("最小化到托盘", self.tray_check)
        self.close_combo = QComboBox()
        self.close_combo.addItem("关闭时询问（退出或最小化到托盘）", "ask")
        self.close_combo.addItem("关闭时直接退出", "exit")
        self.close_combo.addItem("关闭时最小化到托盘", "tray")
        form.addRow("关闭窗口行为", self.close_combo)
        self.update_check = QCheckBox("检查更新（尚未实现，禁用）")
        self.update_check.setEnabled(False)
        self.update_check.setToolTip("更新服务器尚未开发，检查更新将在后续阶段实现")
        form.addRow("检查更新", self.update_check)
        card1_lay.addLayout(form)
        layout.addWidget(card1)

        bar = QHBoxLayout()
        save = QPushButton("保存窗口设置")
        save.clicked.connect(self.save_window_settings)
        bar.addWidget(save)
        sync_settings = QPushButton("同步与重试设置")
        sync_settings.setProperty("btnKind", "secondary")
        sync_settings.clicked.connect(win.open_settings)
        bar.addWidget(sync_settings)
        view_log = QPushButton("查看运行日志")
        view_log.setProperty("btnKind", "secondary")
        view_log.clicked.connect(lambda: LogViewDialog(self).exec())
        bar.addWidget(view_log)
        bar.addStretch(1)
        layout.addLayout(bar)

        # 数据库状态卡片
        card2, il = _card_frame("数据库状态")
        self.db_label = QLabel()
        self.db_label.setWordWrap(True)
        il.addWidget(self.db_label)
        layout.addWidget(card2)
        layout.addWidget(hint("关闭窗口行为说明：选择「最小化到托盘」后，点击关闭按钮程序转入系统托盘继续运行"
                              "（后台调度/同步不中断）；选择「退出」则走安全关闭流程（等待后台任务收尾，不强制终止）。"
                              "托盘图标双击可恢复窗口，右键菜单可退出。默认关闭行为为「退出」（走安全关闭流程）。", "info"))
        layout.addStretch(1)
        self.refresh()

    def refresh(self):
        data = load_ui_settings(self.win.repo)
        self.tray_check.setChecked(bool(data.get("minimize_to_tray", True)))
        idx = self.close_combo.findData(data.get("close_action", "exit"))
        self.close_combo.setCurrentIndex(idx if idx >= 0 else 0)
        db = self.win.repo.db
        try:
            with db.transaction() as c:
                version = int(c.execute("PRAGMA user_version").fetchone()[0])
                counts = {t: int(c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
                          for t in ("tasks", "send_logs", "send_executions", "review_logs")}
            self.db_label.setText(
                f"软件版本：TaskPilot 开发测试版 {APP_VERSION}（UI 基准 TP-UI-001）\n"
                f"数据库文件：{db.path}\n"
                f"数据库结构版本：v{version}（当前程序支持 v{SCHEMA_VERSION}）\n"
                f"数据量：任务 {counts['tasks']} 条 · 发送日志 {counts['send_logs']} 条 · "
                f"执行记录 {counts['send_executions']} 条 · 核验记录 {counts['review_logs']} 条（历史数据不删除）")
        except Exception as e:
            self.db_label.setText(f"数据库状态读取失败：{e}")

    def save_window_settings(self):
        data = load_ui_settings(self.win.repo)
        data["minimize_to_tray"] = self.tray_check.isChecked()
        data["close_action"] = self.close_combo.currentData()
        save_ui_settings(self.win.repo, data)
        self.win.reload_ui_settings()
        QMessageBox.information(self, "已保存", "窗口行为设置已保存（重启后保留）。")