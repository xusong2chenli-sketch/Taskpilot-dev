"""软件授权页（TP-LIC-001 接入）。

授权服务已接入本地校验逻辑（自包含签名令牌 + 设备指纹绑定 + 离线宽限 +
防时间回拨）。真实授权服务器尚未部署：激活码由本地模拟签发器生成
（scripts/license_mock_issue.py），页面所有授权结论均如实标注「模拟签发」。
未配置校验密钥时保持占位模式，不显示任何虚假的已授权结果。
"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
                               QFormLayout, QFrame, QMessageBox, QCheckBox, QScrollArea, QGridLayout)
from PySide6.QtCore import Qt

from ..components.feedback import hint
from ..components.page_header import PageHeader
from ..styles import theme
from ...services.device_id import SOURCE_WIN_MACHINE_GUID
from ...services.license_service import (LicenseError, LicenseService,
                                         REASON_NOT_ACTIVATED)
from ...services.security_audit import audit_summary, windows_acl_note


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


class LicensePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.service = LicenseService(win.repo)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = PageHeader("软件授权", "一机一码授权 · 本地校验已启用（签发为模拟，服务器未部署）")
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
        self.mode_hint = hint("校验密钥未配置（环境变量 TASKPILOT_LICENSE_SECRET），"
                              "当前为占位模式：不校验授权、不限制功能，仅开发测试用途。", "warn")
        grid.addWidget(self.mode_hint, 0, 0, 1, 2)

        # 左列：授权状态
        card, cl = _card_frame("授权状态")
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        self.status_label = QLabel("读取中…")
        form.addRow("授权状态", self.status_label)
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("粘贴激活码（TP1- 开头）")
        form.addRow("激活码", self.code_input)
        self.bind_label = QLabel("-")
        form.addRow("设备绑定状态", self.bind_label)
        self.exp_label = QLabel("-")
        form.addRow("授权有效期", self.exp_label)
        self.offline_label = QLabel("-")
        form.addRow("离线授权状态", self.offline_label)
        self.server_label = QLabel("-")
        form.addRow("授权服务器连接", self.server_label)
        cl.addLayout(form)
        self.activate_btn = QPushButton("激活")
        self.activate_btn.clicked.connect(self._on_activate)
        cl.addWidget(self.activate_btn)
        row = QHBoxLayout()
        self.deactivate_btn = QPushButton("解除激活")
        self.deactivate_btn.setToolTip("清除本机授权记录（模拟签发环境用于重置测试状态）")
        self.deactivate_btn.clicked.connect(self._on_deactivate)
        row.addWidget(self.deactivate_btn)
        row.addStretch(1)
        cl.addLayout(row)
        grid.addWidget(card, 1, 0, Qt.AlignTop)

        # 右列：安全加固
        # TP-SEC-001：授权强制校验开关 + 安全审计入口
        gate_card, gl = _card_frame("安全加固（TP-SEC-001）")
        self.enforce_check = QCheckBox("强制授权校验（未授权时拦截任务执行，fail closed）")
        self.enforce_check.setToolTip(
            "关闭（默认·开发测试模式）：授权状态仅作展示，不拦截调度执行。\n"
            "开启：调度器每轮执行前实时校验软件授权；未激活/过期/换密钥/\n"
            "校验异常一律拦截本轮执行，任务保持原状态等待恢复。")
        self.enforce_check.toggled.connect(self._on_enforce_toggle)
        gl.addWidget(self.enforce_check)
        self.enforce_hint = QLabel("")
        self.enforce_hint.setWordWrap(True)
        gl.addWidget(self.enforce_hint)
        self.audit_btn = QPushButton("运行安全审计")
        self.audit_btn.clicked.connect(self._on_audit)
        gl.addWidget(self.audit_btn)
        self.audit_label = QLabel("审计未运行。审计为只读检查：凭据明文、配置损坏、"
                                  "日志目录、本地接口守卫；结果不含任何敏感原文。")
        self.audit_label.setWordWrap(True)
        gl.addWidget(self.audit_label)
        self.acl_label = QLabel(windows_acl_note())
        self.acl_label.setWordWrap(True)
        gl.addWidget(self.acl_label)
        grid.addWidget(gate_card, 1, 1, Qt.AlignTop)
        grid.setRowStretch(2, 1)
        self.refresh()

    def _on_enforce_toggle(self, checked):
        settings = getattr(self.win, "settings", None)
        if settings is None:
            return
        value = settings.set_enforce_license(checked)
        self.enforce_hint.setText(
            "已开启：调度执行前强制校验授权，未授权/校验异常一律拦截（fail closed）。"
            if value else
            "已关闭（开发测试模式）：授权状态仅作展示，不拦截任务执行。")

    def _on_audit(self):
        try:
            summary = audit_summary(getattr(self.win.repo, "db", None))
        except Exception as exc:  # noqa: BLE001 —— 审计异常不外泄细节
            self.audit_label.setText("审计运行失败：%s（请检查数据目录权限）" % type(exc).__name__)
            return
        findings = summary["findings"]
        if not findings:
            self.audit_label.setText("安全审计完成：未发现问题。")
            return
        warn = summary["warn"]
        lines = ["安全审计完成：%d 项提示、%d 项风险。" % (summary["info"], warn)]
        for f in findings[:8]:
            mark = "⚠" if f["level"] == "warn" else "ℹ"
            lines.append("%s %s" % (mark, f["detail"]))
        if len(findings) > 8:
            lines.append("…另有 %d 项（完整清单见日志）" % (len(findings) - 8))
        self.audit_label.setText("\n".join(lines))

    def _on_activate(self):
        code = self.code_input.text().strip()
        if not code:
            QMessageBox.information(self, "软件授权", "请先粘贴激活码。")
            return
        try:
            st = self.service.activate(code)
        except LicenseError as exc:
            QMessageBox.warning(self, "激活失败", str(exc))
            self.refresh()
            return
        self.code_input.clear()
        if st.get("licensed"):
            QMessageBox.information(self, "软件授权", "激活成功：%s" % st.get("message", ""))
        else:
            QMessageBox.warning(self, "激活未通过", st.get("message", "激活未通过"))
        self.refresh()
        self._sync_shell_badges()

    def _sync_shell_badges(self):
        refresh = getattr(self.win, "_refresh_license_badges", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:  # noqa: BLE001 —— 联动失败不影响本页已如实展示的状态
                pass

    def _on_deactivate(self):
        self.service.deactivate()
        self.refresh()
        self._sync_shell_badges()

    def refresh(self):
        settings = getattr(self.win, "settings", None)
        if settings is not None:
            try:
                self.enforce_check.blockSignals(True)
                self.enforce_check.setChecked(settings.get_enforce_license())
                self.enforce_check.blockSignals(False)
            except Exception:  # noqa: BLE001
                pass
        st = self.service.status()
        placeholder = st.get("mode") == "placeholder"
        self.mode_hint.setVisible(placeholder)
        self.mode_hint.setText("校验密钥未配置（环境变量 TASKPILOT_LICENSE_SECRET），"
                               "当前为占位模式：不校验授权、不限制功能，仅开发测试用途。"
                               "激活需要先由项目负责人配置模拟签发密钥。")
        if placeholder:
            self.status_label.setText("占位模式（未配置校验密钥，本版本不校验授权）")
            self.bind_label.setText("未启用")
            self.exp_label.setText("暂不可用（无授权记录）")
            self.offline_label.setText("未启用")
            self.server_label.setText("未接入（授权服务器尚未开发，不发起连接）")
            self.activate_btn.setEnabled(False)
            self.deactivate_btn.setEnabled(False)
            return
        self.activate_btn.setEnabled(True)
        if st.get("licensed"):
            if st.get("offline_grace"):
                self.status_label.setText("已授权（模拟签发 · 离线宽限期内，需尽快重新激活续验）")
            else:
                self.status_label.setText("已授权（模拟签发 · 非生产授权服务器）")
        else:
            if st.get("reason") == REASON_NOT_ACTIVATED:
                self.status_label.setText("未激活")
            else:
                self.status_label.setText("未授权：%s" % st.get("message", st.get("reason", "")))
        src = st.get("bind_source")
        if st.get("device_bound"):
            if src == SOURCE_WIN_MACHINE_GUID:
                self.bind_label.setText("已绑定（Windows MachineGuid 指纹 %s）" % st.get("device_id_short", ""))
            else:
                self.bind_label.setText("已绑定（开发回退指纹 %s · 弱绑定，非生产级硬件锁定）"
                                        % st.get("device_id_short", ""))
        else:
            self.bind_label.setText("未绑定（尚未激活）")
        exp = st.get("expires_at")
        self.exp_label.setText(exp if exp else ("长期有效（无到期限制）" if st.get("licensed") else "暂不可用（无授权记录）"))
        if st.get("licensed"):
            if st.get("offline_grace"):
                self.offline_label.setText("离线宽限中（复验期限 %s 已过，7 天宽限内仍有效）" % st.get("revalidate_by"))
            elif st.get("revalidate_by"):
                self.offline_label.setText("正常（服务器复验期限 %s，断网后进入 7 天宽限）" % st.get("revalidate_by"))
            else:
                self.offline_label.setText("正常（该授权无复验期限要求）")
        else:
            self.offline_label.setText("未启用（无有效授权）")
        self.server_label.setText("未接入（授权服务器尚未部署，激活码为本地模拟签发）")
