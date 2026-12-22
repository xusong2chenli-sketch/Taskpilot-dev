"""工作台首页（TP-UI-001 §4）：核心数据卡片 + 运行状态区域 + 最近任务列表。

数据卡片全部来自 repo.dashboard_stats()（SQLite 真实统计），禁止固定假数据；
口径在卡片 note 中明示。最近任务可双击查看详情。
"""
from datetime import datetime

from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
                               QTableWidget, QHeaderView, QTableWidgetItem)
from PySide6.QtCore import Signal, Qt

from ...models import task_display_name
from ..components.status_card import StatusCard
from ..components.status_badge import status_label
from ..components.feedback import hint, empty_label, sync_table_empty, report_error
from ..styles import theme


class DashboardPage(QWidget):
    task_detail_requested = Signal(int)

    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(theme.SPACING)
        title = QLabel("工作台")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("运行总览 · 数据来自本机 SQLite 真实统计 · 发送与同步当前均为模拟功能")
        subtitle.setObjectName("PageSubtitle")
        layout.addWidget(subtitle)
        layout.addWidget(hint("开发测试版：企业微信发送与外部平台同步均为模拟功能，不会真实发送消息、"
                              "不连接外部平台；企微登录检测与真实 API 尚未接入。", "warn"))

        # 核心数据卡片（六张：TP-UI-002-01 增加任务总数，其余口径不变）
        cards = QHBoxLayout()
        cards.setSpacing(theme.SPACING)
        self.card_all = StatusCard("任务总数", "口径：库内全部任务")
        self.card_today = StatusCard("今日任务总数", "口径：计划时间为今日的任务")
        self.card_success = StatusCard("发送成功", "累计已成功（模拟/完成终态）")
        self.card_waiting = StatusCard("等待执行", "累计待发送与等待重试")
        self.card_failed = StatusCard("发送失败", "累计失败任务")
        self.card_review = StatusCard("待人工核验", "结果不确定，等待人工处理")
        for card in (self.card_all, self.card_today, self.card_success, self.card_waiting,
                     self.card_failed, self.card_review):
            cards.addWidget(card)
        layout.addLayout(cards)

        # 运行状态区域
        self.status_frame = QFrame()
        self.status_frame.setObjectName("Card")
        sf = QVBoxLayout(self.status_frame)
        sf.setContentsMargins(16, 12, 16, 12)
        sf.setSpacing(4)
        st = QLabel("运行状态")
        st.setObjectName("CardTitle")
        sf.addWidget(st)
        self.run_status_label = QLabel()
        self.run_status_label.setWordWrap(True)
        sf.addWidget(self.run_status_label)
        layout.addWidget(self.status_frame)

        # 最近任务列表
        rt = QLabel("最近任务（双击查看详情）")
        rt.setObjectName("CardTitle")
        layout.addWidget(rt)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["外部任务编号", "任务标题", "目标群名称", "计划执行时间",
                                              "当前状态", "最近执行结果", "任务ID"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setColumnHidden(6, True)  # 任务ID 仅内部用于详情跳转
        self.table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        self.table.doubleClicked.connect(self._on_double_click)
        layout.addWidget(self.table, 1)
        self.empty = empty_label("暂无任务：可在「任务管理」新增，或在「平台数据同步」执行模拟同步")
        layout.addWidget(self.empty)

    def refresh(self):
        try:
            self._refresh_impl()
        except Exception as exc:  # TP-UI-002-08：数据加载失败不崩溃，统一提示
            report_error(self, "工作台数据加载失败", exc)

    def _refresh_impl(self):
        win = self.win
        from ...time_utils import business_now
        stats = win.repo.dashboard_stats(business_now().strftime("%Y-%m-%d"))  # R3 §3：业务时区
        self.card_all.set_value(stats["all_total"])
        self.card_today.set_value(stats["today_total"])
        self.card_success.set_value(stats["success_total"], color=theme.SUCCESS)
        self.card_waiting.set_value(stats["waiting_total"], color=theme.WARNING)
        self.card_failed.set_value(stats["failed_total"], color=theme.DANGER)
        self.card_review.set_value(stats["review_total"], color=theme.WARNING)

        node = win.node_service.get_node()
        node_text = {"configured": f"已配置（{node['wxid']}）",
                     "pending_confirm": "待确认（存在多个历史账号，执行暂停）",
                     "unconfigured": "未配置（配置前不导入/执行任务）"}.get(node["state"], node["state"])
        config = win.api_config.get_config()
        conn_state = {"unconfigured": "未配置", "mock_only": "仅模拟（无真实接口资料）",
                      "real_configured": "真实平台已配置（只读，未验证连接）",
                      "connected_verified": "真实平台连接已验证（只读）"}.get(
            config.get("connection_state"), config.get("connection_state") or "未配置")
        # TP-API-001-R1：数据源描述按当前适配器如实区分（模拟≠真实只读）
        adapter = getattr(win.sync, "adapter", None)
        if adapter is not None and not getattr(adapter, "simulated", True):
            source_text = "真实平台只读数据源（hnwb.net，本阶段不发送）"
        else:
            source_text = "模拟数据源，未连接外部平台"
        interval = win.settings.get_sync_interval()
        auto_text = "开启" if config.get("auto_sync_enabled", True) else "暂停"
        active = win.repo.active_lease_count()
        exec_text = f"执行中 {active} 条（活跃租约）" if active else "空闲（无在途执行）"
        error_text = config.get("last_sync_error") or "无"
        self.run_status_label.setText(
            f"本机节点 wxid：{node_text}\n"
            f"外部平台同步状态：{conn_state}（{source_text}）\n"
            f"最近同步时间：{config.get('last_sync_at') or '尚未同步'}    "
            f"自动同步：{auto_text}（间隔 {interval} 秒）\n"
            f"任务执行状态：{exec_text}；调度：{win._last_schedule_summary}\n"
            f"当前运行异常（最近同步错误）：{error_text}")

        rows = win.repo.recent_tasks(10)
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            title = row.get("title") or task_display_name(row.get("external_task_id"), row.get("title")) or "-"
            if not row.get("title"):
                title = row.get("group_name") or "-"
            last = row.get("last_result") or "尚未执行"
            values = [row.get("external_task_id") or "-", title, row["group_name"],
                      row["scheduled_at"], status_label(row["status"]), last, row["id"]]
            for j, v in enumerate(values):
                item = QTableWidgetItem(str(v if v is not None else ""))
                if j == 4:
                    item.setForeground(Qt.gray)
                self.table.setItem(i, j, item)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        for col, width in enumerate((150, 160, 150, 165, 110, 220)):
            self.table.setColumnWidth(col, width)
        self.table.setColumnHidden(6, True)  # 任务ID 隐藏列（双击详情用）
        sync_table_empty(self.table, self.empty, len(rows))

    def _on_double_click(self, index):
        item = self.table.item(index.row(), 6)
        if item:
            self.task_detail_requested.emit(int(item.text()))