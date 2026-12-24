"""TP-NOTIFY-001 通知中心与通知设置对话框。

NotificationDialog：应用内通知列表（最近 50 条，只读），支持刷新、全部标记已读、
打开通知设置。NotifySettingsDialog：编辑 notify_config（总开关/渠道/六分类
enabled+tray/抑制窗口/限频/授权到期提醒天数），保存经 NotificationService
.update_config 合并钳制后落 app_settings 单键 notify_config。

展示内容均为落库前已脱敏的摘要（标题 120 字/正文 200 字硬截断），
本对话框不渲染任何凭据、消息正文原文或客户信息。
"""
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QTextEdit, QCheckBox, QSpinBox, QGroupBox, QGridLayout,
                               QWidget)

from ...services.notify_service import (ALL_CATEGORIES, CATEGORY_LABELS,
                                        CAT_SEND_SUCCESS)
from .feedback import hint

_LEVEL_MARK = {"error": "错误", "warn": "警告", "info": "信息"}


def _btn(b, kind="secondary"):
    b.setProperty("btnKind", kind)
    return b


class NotifySettingsDialog(QDialog):
    """通知设置：全部选项均为本地行为配置，不含凭据，直接明文持久化。"""

    def __init__(self, parent, notify_service):
        super().__init__(parent)
        self.notify = notify_service
        cfg = notify_service.get_config()
        self.setWindowTitle("通知设置")
        self.resize(520, 560)
        lay = QVBoxLayout(self)
        lay.addWidget(hint("通知规则：同步失败、发送失败/成功（模拟标注）、待人工确认、"
                           "授权提醒、系统异常。应用内通知始终落库展示；系统通知=Windows "
                           "托盘气泡。相同事件在抑制窗口内自动合并，每分类限频防刷屏。", "info"))

        self.chk_enabled = QCheckBox("启用通知")
        self.chk_enabled.setChecked(bool(cfg.get("enabled")))
        lay.addWidget(self.chk_enabled)

        ch_grp = QGroupBox("通知渠道")
        ch_lay = QHBoxLayout(ch_grp)
        self.chk_in_app = QCheckBox("应用内通知中心")
        self.chk_in_app.setChecked(bool(cfg["channels"].get("in_app", True)))
        self.chk_tray = QCheckBox("系统托盘气泡")
        self.chk_tray.setChecked(bool(cfg["channels"].get("system_tray", True)))
        ch_lay.addWidget(self.chk_in_app)
        ch_lay.addWidget(self.chk_tray)
        ch_lay.addStretch(1)
        lay.addWidget(ch_grp)

        cat_grp = QGroupBox("通知分类")
        grid = QGridLayout(cat_grp)
        grid.addWidget(QLabel("分类"), 0, 0)
        grid.addWidget(QLabel("启用"), 0, 1)
        grid.addWidget(QLabel("托盘气泡"), 0, 2)
        self._cat_checks = {}
        for i, cat in enumerate(ALL_CATEGORIES, start=1):
            c_cfg = cfg["categories"].get(cat, {})
            grid.addWidget(QLabel("%s（%s）" % (CATEGORY_LABELS.get(cat, cat), cat)), i, 0)
            en = QCheckBox()
            en.setChecked(bool(c_cfg.get("enabled", True)))
            tray = QCheckBox()
            tray.setChecked(bool(c_cfg.get("tray", cat != CAT_SEND_SUCCESS)))
            grid.addWidget(en, i, 1)
            grid.addWidget(tray, i, 2)
            self._cat_checks[cat] = (en, tray)
        lay.addWidget(cat_grp)

        form_grp = QGroupBox("频率与提醒")
        fl = QVBoxLayout(form_grp)
        self.spin_suppress = QSpinBox()
        self.spin_suppress.setRange(30, 86400)
        self.spin_suppress.setSuffix(" 秒")
        self.spin_suppress.setValue(int(cfg.get("suppress_window_seconds", 300)))
        self.spin_rate = QSpinBox()
        self.spin_rate.setRange(1, 60)
        self.spin_rate.setSuffix(" 条/分钟")
        self.spin_rate.setValue(int(cfg.get("rate_limit_per_minute", 6)))
        self.spin_days = QSpinBox()
        self.spin_days.setRange(1, 30)
        self.spin_days.setSuffix(" 天")
        self.spin_days.setValue(int(cfg.get("license_reminder_days", 7)))
        row = QHBoxLayout()
        row.addWidget(QLabel("重复抑制窗口"))
        row.addWidget(self.spin_suppress)
        row.addWidget(QLabel("限频"))
        row.addWidget(self.spin_rate)
        fl.addLayout(row)
        fl.addWidget(QLabel("授权到期提前提醒天数"))
        fl.addWidget(self.spin_days)
        lay.addWidget(form_grp)

        self.status_label = QLabel("")
        lay.addWidget(self.status_label)
        btns = QHBoxLayout()
        btns.addStretch(1)
        save = _btn(QPushButton("保存"), "primary")
        save.clicked.connect(self._save)
        close = _btn(QPushButton("关闭"))
        close.clicked.connect(self.reject)
        btns.addWidget(save)
        btns.addWidget(close)
        lay.addLayout(btns)

    def _save(self):
        partial = {
            "enabled": self.chk_enabled.isChecked(),
            "channels": {"in_app": self.chk_in_app.isChecked(),
                         "system_tray": self.chk_tray.isChecked()},
            "categories": {cat: {"enabled": en.isChecked(), "tray": tray.isChecked()}
                           for cat, (en, tray) in self._cat_checks.items()},
            "suppress_window_seconds": self.spin_suppress.value(),
            "rate_limit_per_minute": self.spin_rate.value(),
            "license_reminder_days": self.spin_days.value(),
        }
        try:
            self.notify.update_config(partial)
        except Exception as e:  # noqa: BLE001 —— 保存失败必须可见，不得假称成功
            self.status_label.setText("保存失败：%s" % e)
            return
        self.status_label.setText("已保存（重启后保留）")


class NotificationDialog(QDialog):
    """通知中心：最近通知列表 + 标记已读 + 设置入口。"""

    def __init__(self, parent, notify_service):
        super().__init__(parent)
        self.notify = notify_service
        self.setWindowTitle("通知中心")
        self.resize(860, 520)
        lay = QVBoxLayout(self)
        self.hint_label = hint("通知记录保留最近展示，正文为脱敏摘要（不含消息原文与凭据）。", "info")
        lay.addWidget(self.hint_label)
        self.text = QTextEdit()
        self.text.setReadOnly(True)
        lay.addWidget(self.text, 1)
        btns = QHBoxLayout()
        refresh = _btn(QPushButton("刷新"))
        refresh.clicked.connect(self._render)
        read_all = _btn(QPushButton("全部标记已读"))
        read_all.clicked.connect(self._mark_all_read)
        settings = _btn(QPushButton("通知设置…"))
        settings.clicked.connect(self._open_settings)
        close = _btn(QPushButton("关闭"), "primary")
        close.clicked.connect(self.accept)
        btns.addWidget(refresh)
        btns.addWidget(read_all)
        btns.addWidget(settings)
        btns.addStretch(1)
        btns.addWidget(close)
        lay.addLayout(btns)
        try:
            self.notify.mark_all_read()  # 查看即视为已读（徽标随即清零）
        except Exception: pass
        self._render()

    def _render(self):
        try:
            rows = self.notify.recent(50)
        except Exception as e:  # noqa: BLE001
            self.text.setPlainText("通知记录暂不可读：%s" % e)
            return
        if not rows:
            self.text.setPlainText("（暂无通知记录。同步失败、发送结果、授权提醒等事件会自动出现在这里。）")
            return
        lines = []
        for r in rows:
            ts = (r.get("created_at") or "").replace("T", " ")[:16]
            label = CATEGORY_LABELS.get(r.get("category"), r.get("category") or "")
            level = _LEVEL_MARK.get(r.get("event_level"), "")
            state = {"pending": "未读", "shown": "已弹出", "read": "已读"}.get(r.get("status"), "")
            merged = r.get("suppress_count") or 0
            tail = ("（同类合并 %d 次）" % merged) if merged else ""
            lines.append("[%s] [%s·%s] %s  <%s>%s" % (ts, label, level, r.get("title", ""), state, tail))
            lines.append("    %s" % (r.get("body") or ""))
        self.text.setPlainText("\n".join(lines))

    def _mark_all_read(self):
        try:
            n = self.notify.mark_all_read()
        except Exception as e:  # noqa: BLE001
            self.hint_label.setText("标记失败：%s" % e)
            return
        self.hint_label.setText("已将 %d 条通知标记为已读。" % n)
        self._render()

    def _open_settings(self):
        NotifySettingsDialog(self, self.notify).exec()
