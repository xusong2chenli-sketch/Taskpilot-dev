"""系统设置页（TP-UI-001 §5.9）。

真实可用：最小化到托盘开关、关闭窗口行为（退出/最小化到托盘）、同步与重试设置、
日志查看、数据库状态、软件版本。未实现项（开机启动/检查更新）禁用并明确说明。
设置持久化到 app_settings（ui_settings 单键 JSON），重启保留。
"""
import json

from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QCheckBox, QComboBox, QFormLayout, QFrame, QDialog,
                               QTextEdit, QMessageBox, QScrollArea, QGridLayout)
from PySide6.QtCore import Qt

from ...config import APP_VERSION, DATA_DIR
from ...migrations import SCHEMA_VERSION
from ..components.feedback import hint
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


class ConfigAuditDialog(QDialog):
    """配置变更审计查看（TP-SET-001）：只读展示掩码后的变更历史。"""

    def __init__(self, parent, config_service):
        super().__init__(parent)
        self.setWindowTitle("配置变更审计（最近 50 条，值已掩码）")
        self.resize(860, 480)
        layout = QVBoxLayout(self)
        layout.addWidget(hint("审计记录所有配置写入：键 / 分类 / 变更前后（敏感值掩码）/ 结果 / 时间。"
                              "只追加不删除；本表不含任何密钥原文。", "info"))
        rows = config_service.change_history(limit=50)
        table = QTextEdit()
        table.setReadOnly(True)
        if not rows:
            table.setPlainText("（暂无配置变更记录）")
        else:
            lines = ["时间 | 键 | 分类 | 变更前 → 变更后 | 结果"]
            for r in rows:
                lines.append("%s | %s | %s | %s → %s | %s" % (
                    r.get("created_at", ""), r.get("key", ""), r.get("category", ""),
                    r.get("from_value") or "（空）", r.get("to_value") or "（空）",
                    r.get("result", "")))
            table.setPlainText("\n".join(lines))
        layout.addWidget(table, 1)
        close = QPushButton("关闭")
        close.clicked.connect(self.accept)
        layout.addWidget(close)


class SettingsPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 0)
        layout.setSpacing(0)
        header = PageHeader("系统设置", "窗口行为 · 统一配置 · 同步与重试 · 日志与数据库状态")
        layout.addWidget(header)

        # 整页滚动容器（对齐 sync/group 页做法）：窗口变矮时不再挤压卡片导致重叠
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll_w = QWidget()
        grid = QGridLayout(scroll_w)
        grid.setContentsMargins(0, 4, 0, 12)
        grid.setHorizontalSpacing(theme.SPACING)
        grid.setVerticalSpacing(theme.SPACING)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        scroll.setWidget(scroll_w)
        layout.addWidget(scroll, 1)

        # ---- 左列：窗口行为设置 ----
        card1, card1_lay = _card_frame("窗口行为设置")
        form = QFormLayout()
        form.setContentsMargins(0, 4, 0, 4)
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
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
        card1_lay.addWidget(hint("关闭窗口行为说明：选择「最小化到托盘」后，点击关闭按钮程序转入系统托盘继续运行"
                                 "（后台调度/同步不中断）；选择「退出」则走安全关闭流程（等待后台任务收尾，不强制终止）。"
                                 "托盘图标双击可恢复窗口，右键菜单可退出。默认关闭行为为「退出」。", "info"))
        save = QPushButton("保存窗口设置")
        save.clicked.connect(self.save_window_settings)
        card1_lay.addWidget(save)
        grid.addWidget(card1, 0, 0, Qt.AlignTop)

        # ---- 右列：TP-SET-001 统一配置管理（类型/范围校验 + 敏感掩码 + 变更审计） ----
        cfg = getattr(win, "config", None)
        card_cfg, cfg_lay = _card_frame("统一配置（运行参数 · 同步 · 安全）")
        self._cfg = cfg
        cfg_form = QFormLayout()
        cfg_form.setContentsMargins(0, 4, 0, 4)
        cfg_form.setSpacing(12)
        cfg_form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        cfg_form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        cfg_lay.addLayout(cfg_form)
        self._cfg_form = cfg_form
        if cfg is not None:
            from PySide6.QtWidgets import QSpinBox
            self.cfg_interval = QSpinBox()
            self.cfg_interval.setRange(5, 3600)
            self.cfg_interval.setSuffix(" 秒")
            self.cfg_interval.setToolTip("拉取外部平台任务的周期（5~3600 秒，越界会被拒绝）")
            cfg_form.addRow("同步间隔", self.cfg_interval)
            self.cfg_retries = QSpinBox()
            self.cfg_retries.setRange(0, 10)
            self.cfg_retries.setToolTip("发送失败后的最大重试次数（0~10）")
            cfg_form.addRow("最大重试次数", self.cfg_retries)
            self.cfg_log_level = QComboBox()
            for lv in ("DEBUG", "INFO", "WARNING", "ERROR"):
                self.cfg_log_level.addItem(lv, lv)
            self.cfg_log_level.setToolTip("日志级别（重启后保持；DEBUG 仅建议排障时短时开启）")
            cfg_form.addRow("日志级别", self.cfg_log_level)
            self.cfg_enforce = QCheckBox("强制授权校验（未授权拦截任务执行）")
            self.cfg_enforce.setToolTip("与软件授权页同一开关（enforce_license_gate），开启后调度每轮校验授权")
            cfg_form.addRow("授权门控", self.cfg_enforce)
            self.cfg_real_send = QCheckBox("启用真实发送（模拟人工键鼠发送到企业微信群）")
            self.cfg_real_send.setToolTip(
                "默认关闭＝所有发送均为模拟。开启后：任务执行时自动激活企业微信窗口，"
                "按群映射后的实际群名搜索会话并粘贴发送（发送时请勿操作鼠标键盘；"
                "群名未映射的任务会被拒绝发送）。")
            cfg_form.addRow("真实发送", self.cfg_real_send)
            self.cfg_node_label = QLabel()
            self.cfg_node_label.setWordWrap(True)
            cfg_form.addRow("节点 wxid", self.cfg_node_label)
            self.cfg_platform_label = QLabel()
            self.cfg_platform_label.setWordWrap(True)
            cfg_form.addRow("平台配置", self.cfg_platform_label)
        cfg_bar = QHBoxLayout()
        cfg_bar.setSpacing(8)
        cfg_save = QPushButton("保存配置")
        cfg_save.clicked.connect(self._save_unified_config)
        cfg_bar.addWidget(cfg_save)
        cfg_reset = QPushButton("恢复运行参数默认")
        cfg_reset.setProperty("btnKind", "secondary")
        cfg_reset.clicked.connect(self._reset_unified_config)
        cfg_bar.addWidget(cfg_reset)
        cfg_audit = QPushButton("变更审计…")
        cfg_audit.setProperty("btnKind", "secondary")
        cfg_audit.clicked.connect(self._open_config_audit)
        cfg_bar.addWidget(cfg_audit)
        cfg_bar.addStretch(1)
        cfg_lay.addLayout(cfg_bar)
        self.cfg_status = QLabel("")
        self.cfg_status.setWordWrap(True)
        cfg_lay.addWidget(self.cfg_status)
        grid.addWidget(card_cfg, 0, 1, Qt.AlignTop)

        # ---- 横向工具条 ----
        bar_wrap = QWidget()
        bar = QHBoxLayout(bar_wrap)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(8)
        sync_settings = QPushButton("同步与重试设置")
        sync_settings.setProperty("btnKind", "secondary")
        sync_settings.clicked.connect(win.open_settings)
        bar.addWidget(sync_settings)
        view_log = QPushButton("查看运行日志")
        view_log.setProperty("btnKind", "secondary")
        view_log.clicked.connect(lambda: LogViewDialog(self).exec())
        bar.addWidget(view_log)
        ops_btn = QPushButton("运维诊断…")
        ops_btn.setProperty("btnKind", "secondary")
        ops_btn.setToolTip("运行诊断 · 数据库备份/恢复 · 日志轮转查看（TP-OPS-001）")
        ops_btn.clicked.connect(self._open_ops_panel)
        bar.addWidget(ops_btn)
        bar.addStretch(1)
        grid.addWidget(bar_wrap, 1, 0, 1, 2)

        # ---- 数据库状态卡片（整行） ----
        card2, il = _card_frame("数据库状态", body_spacing=8)
        self.db_label = QLabel()
        self.db_label.setWordWrap(True)
        il.addWidget(self.db_label)
        grid.addWidget(card2, 2, 0, 1, 2, Qt.AlignTop)
        grid.setRowStretch(3, 1)
        self.refresh()

    def refresh(self):
        data = load_ui_settings(self.win.repo)
        self.tray_check.setChecked(bool(data.get("minimize_to_tray", True)))
        idx = self.close_combo.findData(data.get("close_action", "exit"))
        self.close_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._load_unified_config()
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

    def _open_ops_panel(self):
        from ..components.ops_panel import OpsPanelDialog
        OpsPanelDialog(self, self.win.repo).exec()

    # ---- TP-SET-001 统一配置读写 ----

    def _load_unified_config(self):
        cfg = getattr(self, "_cfg", None)
        if cfg is None or not hasattr(self, "cfg_interval"):
            return
        self.cfg_interval.setValue(cfg.get_sync_interval())
        self.cfg_retries.setValue(cfg.get_max_retries())
        idx = self.cfg_log_level.findData(cfg.get_log_level())
        self.cfg_log_level.setCurrentIndex(idx if idx >= 0 else 1)
        self.cfg_enforce.blockSignals(True)
        self.cfg_enforce.setChecked(cfg.get_enforce_license())
        self.cfg_enforce.blockSignals(False)
        self.cfg_real_send.blockSignals(True)
        self.cfg_real_send.setChecked(cfg.get_real_send())
        self.cfg_real_send.blockSignals(False)
        node = cfg.get_node_wxid()
        state_map = {"configured": "已配置", "unconfigured": "未配置",
                     "pending_confirm": "待确认"}
        self.cfg_node_label.setText("（%s）" % state_map.get(node.get("state", ""), node.get("state", "")))
        parts = []
        for platform in ("hnwb", "sxjob"):
            info = cfg.get_platform(platform)
            key_state = ("已配置 " + info["api_key_masked"]) if info["has_key"] else "未配置密钥"
            parts.append("%s：%s · %s" % (platform, key_state, info["connection_state"]))
        self.cfg_platform_label.setText("；".join(parts) + "（密钥仅掩码展示）")

    def _save_unified_config(self):
        cfg = getattr(self, "_cfg", None)
        if cfg is None:
            return
        problems = []
        result = cfg.set_sync_interval(self.cfg_interval.value())
        if not result.get("ok"):
            problems.append(result["error"])
        result = cfg.set_max_retries(self.cfg_retries.value())
        if not result.get("ok"):
            problems.append(result["error"])
        result = cfg.set_log_level(self.cfg_log_level.currentData())
        if not result.get("ok"):
            problems.append(result["error"])
        else:
            cfg.apply_log_level()
        if self.cfg_enforce.isChecked() != cfg.get_enforce_license():
            if not self._confirm_enforce_toggle(self.cfg_enforce.isChecked()):
                self.cfg_enforce.blockSignals(True)
                self.cfg_enforce.setChecked(not self.cfg_enforce.isChecked())
                self.cfg_enforce.blockSignals(False)
                problems.append("授权门控切换已取消")
            else:
                cfg.set_enforce_license(self.cfg_enforce.isChecked())
        if self.cfg_real_send.isChecked() != cfg.get_real_send():
            enabling = self.cfg_real_send.isChecked()
            if not self._confirm_real_send_toggle(enabling):
                self.cfg_real_send.blockSignals(True)
                self.cfg_real_send.setChecked(not enabling)
                self.cfg_real_send.blockSignals(False)
                problems.append("真实发送切换已取消")
            else:
                cfg.set_real_send(enabling)
                if hasattr(self.win, "_refresh_topbar"):
                    self.win._refresh_topbar()
        if problems:
            self.cfg_status.setText("部分配置未保存：" + "；".join(problems))
            QMessageBox.warning(self, "配置校验", "以下配置项被拒绝：\n" + "\n".join(problems))
        else:
            self.cfg_status.setText("统一配置已保存并写入变更审计。")

    def _confirm_enforce_toggle(self, enabling: bool) -> bool:
        box = QMessageBox(self)
        if enabling:
            box.setWindowTitle("开启强制授权校验")
            box.setText("开启后：每轮任务执行前实时校验软件授权，未激活/过期/换设备/校验异常\n"
                        "一律拦截执行（fail closed）。当前为模拟授权环境，请确认知悉。\n\n确认开启？")
            box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            return box.exec() == QMessageBox.Yes
        box.setWindowTitle("关闭强制授权校验")
        box.setText("关闭后调度执行不再校验软件授权（开发测试模式）。\n\n确认关闭？")
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def _confirm_real_send_toggle(self, enabling: bool) -> bool:
        box = QMessageBox(self)
        if enabling:
            box.setWindowTitle("开启真实发送")
            box.setText("开启后：任务执行将通过模拟人工键鼠（激活企业微信窗口 → 搜索群 → "
                        "粘贴 → Enter）把消息【真实发送】到企业微信群，群内成员可见！\n\n"
                        "使用前提与注意事项：\n"
                        "1. 企业微信保持登录，且允许程序切换前台窗口；\n"
                        "2. 发送瞬间请勿操作鼠标键盘，发送期间软件互斥排队；\n"
                        "3. 任务群必须已在「群配置管理」建立到实际企微群名的映射，"
                        "未映射的任务会被拒绝发送；\n"
                        "4. 发送结果不确定的任务会转「待人工核验」，绝不自动重发。\n\n"
                        "确认开启真实发送？")
            box.setIcon(QMessageBox.Warning)
        else:
            box.setWindowTitle("关闭真实发送")
            box.setText("关闭后所有发送恢复为模拟结果（不触碰企业微信）。\n\n确认关闭？")
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def _reset_unified_config(self):
        cfg = getattr(self, "_cfg", None)
        if cfg is None:
            return
        box = QMessageBox(self)
        box.setWindowTitle("恢复运行参数默认")
        box.setText("将恢复：同步间隔 30 秒、最大重试 3 次、日志级别 INFO、授权门控关闭。\n"
                    "不会清除节点配置与平台密钥。确认恢复？")
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if box.exec() != QMessageBox.Yes:
            return
        result = cfg.reset_defaults()
        if result.get("ok"):
            self._load_unified_config()
            self.cfg_status.setText("已恢复默认：" + "、".join(result.get("changed", [])))

    def _open_config_audit(self):
        cfg = getattr(self, "_cfg", None)
        if cfg is None:
            return
        ConfigAuditDialog(self, cfg).exec()