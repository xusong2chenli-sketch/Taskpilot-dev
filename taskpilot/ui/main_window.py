import os

from PySide6.QtWidgets import (QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
    QTableWidget,QTableWidgetItem,QMessageBox,QDialog,QFormLayout,QLineEdit,QTextEdit,QDateTimeEdit,
    QComboBox,QSpinBox,QInputDialog,QCheckBox,QStackedWidget,QSystemTrayIcon,QMenu,QSizePolicy)
from PySide6.QtCore import QDateTime,QTimer,Signal,Qt
from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor
from ..config import APP_VERSION, resource_path
from ..models import Task,task_display_name
from ..services.task_service import TaskService
from ..services.scheduler import TaskScheduler
from ..services.sync_service import SyncService,MockTaskAdapter
from ..adapters.mock_api_adapter import HttpMockApiAdapter  # TP-API-001：真实 HTTP 模拟平台适配器
from ..adapters.real_api_adapter import RealApiAdapter,HnwbReadonlyClient  # TP-API-001-R1：真实只读
from ..services.settings_service import SettingsService,MIN_SYNC_INTERVAL,MAX_SYNC_INTERVAL
from ..services.account_service import AccountService,AccountRepository
from ..services.node_service import NodeService
from ..services.review_service import ReviewService
from ..services.api_config_service import ApiConfigService,PLATFORM_HNWB,PLATFORM_SXJOB,SUPPORTED_PLATFORMS,PLATFORM_LABELS
from ..adapters.sxjob_api_adapter import SxjobApiAdapter,SxjobReadonlyClient  # TP-API-001-R2：sxjob 职位列表只读
from ..services.task_group_service import TaskGroupService
from ..services.group_mapping_service import GroupMappingService  # TP-API-001-R1：外部群标识映射
from ..services.job_info_service import JobInfoService  # TP-API-001-R1：职位消息
from ..services.workbench_service import WorkbenchService  # TP-UI-003：工作台只读统计/日志/账簿服务
from ..services.license_service import LicenseService  # TP-LIC-001：软件授权本地校验
from ..services.config_service import ConfigService  # TP-SET-001：统一配置管理门面
from ..services.event_bus import EventBus,publish_license_state_change  # TP-CALLBACK-001：内部事件总线
from ..services.notify_service import NotificationService  # TP-NOTIFY-001：事件→通知规则引擎
from ..workers import SchedulerWorker,SyncWorker,BackgroundRunner,PlatformQueryWorker
# TP-UI-001：统一壳组件与页面（STATUS_LABELS/status_label 唯一定义处迁至 status_badge，
# 此处导入保持 main_window 命名空间同名，旧测试 patch/引用兼容）
from .components.sidebar import Sidebar
from .components.topbar import TopBar
from .components.notify_center import NotificationDialog  # TP-NOTIFY-001：通知中心
from .components.status_badge import STATUS_LABELS,status_label
from .components.feedback import report_error
from .styles import theme
from .styles.theme import apply_theme
from .pages.dashboard_page import DashboardPage
from .pages.task_page import TaskPage,TaskDetailDialog
from .pages.schedule_page import SchedulePage
from .pages.group_page import GroupPage
from .pages.sync_page import SyncPage
from .pages.history_page import HistoryPage
from .pages.review_page import ReviewPage
from .pages.node_page import NodePage
from .pages.license_page import LicensePage
from .pages.settings_page import SettingsPage,load_ui_settings

# 状态中文显示映射已迁至 components/status_badge.py（顶部导入，命名空间保持兼容）

class TaskDialog(QDialog):
    def __init__(self, parent=None, row=None):
        super().__init__(parent); self.setWindowTitle("任务信息"); self.resize(480,360)
        # 编辑时保留原任务的状态/来源/外部 ID/主键，避免编辑把已处理任务重置为 pending 导致重复发送
        self._original = dict(row) if row else None
        form=QFormLayout(self)
        self.wxid=QLineEdit(); self.group=QLineEdit(); self.message=QTextEdit(); self.when=QDateTimeEdit(QDateTime.currentDateTime())
        self.when.setCalendarPopup(True); self.when.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        form.addRow("企微账号标识 wxid",self.wxid); form.addRow("群名称",self.group); form.addRow("消息内容",self.message); form.addRow("计划时间",self.when)
        buttons=QHBoxLayout(); ok=QPushButton("保存"); cancel=QPushButton("取消"); buttons.addWidget(ok); buttons.addWidget(cancel); form.addRow(buttons)
        ok.clicked.connect(self.accept); cancel.clicked.connect(self.reject)
        if row:
            self.wxid.setText(row["wxid"]); self.group.setText(row["group_name"]); self.message.setPlainText(row["message"])
            dt=QDateTime.fromString(row["scheduled_at"],"yyyy-MM-ddTHH:mm:ss")
            if dt.isValid(): self.when.setDateTime(dt)
    def task(self):
        task = Task(wxid=self.wxid.text().strip(),group_name=self.group.text().strip(),message=self.message.toPlainText().strip(),scheduled_at=self.when.dateTime().toString("yyyy-MM-ddTHH:mm:ss"))
        if self._original:
            task.id = self._original.get("id")
            task.status = self._original.get("status", "pending")
            task.source = self._original.get("source", "manual")
            task.external_task_id = self._original.get("external_task_id")
        return task

class NodeEditDialog(QDialog):
    """配置/修改唯一节点 wxid 信息（0.1.4 单节点规则，无第二个节点入口）。"""
    def __init__(self,parent=None,node=None):
        super().__init__(parent); self.setWindowTitle("节点 wxid 配置"); self.resize(420,240)
        form=QFormLayout(self)
        self.wxid=QLineEdit(); self.name=QLineEdit(); self.note=QLineEdit()
        form.addRow("节点标识 wxid（必填）",self.wxid); form.addRow("节点名称",self.name)
        form.addRow("备注",self.note)
        hint=QLabel("一台电脑只允许配置一个节点 wxid；任务 wxid 必须与其完全一致才会被接收和执行。\n"
                    "wxid 将去除首尾空格后按字符串精确匹配（区分大小写）。")
        hint.setStyleSheet("color:#555;padding:6px"); form.addRow(hint)
        buttons=QHBoxLayout(); ok=QPushButton("保存"); cancel=QPushButton("取消"); buttons.addWidget(ok); buttons.addWidget(cancel); form.addRow(buttons)
        ok.clicked.connect(self.accept); cancel.clicked.connect(self.reject)
        if node:
            self.wxid.setText(node.get("wxid") or ""); self.name.setText(node.get("display_name") or "")
            self.note.setText(node.get("note") or "")
    def values(self):
        return dict(wxid=self.wxid.text().strip(),display_name=self.name.text().strip(),
                    note=self.note.text().strip())

class NodeConfigDialog(QDialog):
    """单节点 wxid 配置界面（0.1.4 P0-07）。

    - 显示当前节点 wxid / 配置状态 / 配置时间 / 节点说明；
    - 未配置：明显提示 + 首次配置入口；待确认：历史账号单选确认（不擅选不删除）；
    - 已配置：仅"修改节点配置"（二次确认）与"修改节点信息"，无新增第二个节点入口；
    - 历史账号档案只读展示（含启用/停用状态），当前节点不可停用；
    - 修改节点后由服务层自动重新校验未完成任务（不匹配停止执行，历史不删除）。
    """
    STATE_LABELS={"unconfigured":"未配置","configured":"已配置","pending_confirm":"待确认（存在多个历史账号）"}

    def __init__(self,parent,node_service:NodeService):
        super().__init__(parent); self.node=node_service
        self.setWindowTitle("节点 wxid 配置"); self.resize(760,520)
        layout=QVBoxLayout(self)
        hint=QLabel("单机单节点规则：一台电脑只允许配置一个节点 wxid，只接收并执行与本机节点 wxid 完全匹配的任务。"
                    "本界面不代表已实现真实企业微信账号切换。")
        hint.setStyleSheet("color:#9b5b00;background:#fff3d8;padding:8px"); layout.addWidget(hint)
        # 当前节点信息卡
        self.info=QLabel(); self.info.setStyleSheet("color:#174a78;background:#e8f1fb;padding:10px;font-size:14px")
        layout.addWidget(self.info)
        # 待确认：历史账号单选列表（仅在 pending_confirm 状态显示）
        self.pending_label=QLabel("检测到多个历史账号：请明确选择唯一节点 wxid（其余账号将停用保留，不会删除）。选择前任务执行保持暂停。")
        self.pending_label.setStyleSheet("color:#a03030;padding:4px"); layout.addWidget(self.pending_label)
        self.pending_table=QTableWidget(0,4)
        self.pending_table.setHorizontalHeaderLabels(["ID","wxid","显示名称","备注"])
        self.pending_table.setSelectionBehavior(QTableWidget.SelectRows); self.pending_table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.pending_table)
        # 历史账号档案（只读展示，保留 0.1.3 六列信息与启用/停用状态）
        layout.addWidget(QLabel("账号档案（历史记录保留，不删除；仅当前节点可执行任务）"))
        self.table=QTableWidget(0,6)
        self.table.setHorizontalHeaderLabels(["ID","wxid","显示名称","状态","备注","实例标签"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows); self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.table)
        bar=QHBoxLayout()
        for label,slot in [("配置节点",self.configure_node),("修改节点配置",self.change_node),
                           ("修改节点信息",self.edit_info),("确认选定节点",self.confirm_pending),
                           ("档案启用/停用",self.toggle_enabled),("关闭",self.accept)]:
            b=QPushButton(label); b.clicked.connect(slot); bar.addWidget(b)
        layout.addLayout(bar); self.refresh()
    def refresh(self):
        node=self.node.get_node()
        state=node["state"]
        if state=="configured":
            acc=self.node.accounts.repo.find_by_wxid(node["wxid"]) or {}
            self.info.setText(f"当前节点 wxid：{node['wxid']}\n配置状态：{self.STATE_LABELS[state]}"
                              f"    配置时间：{node.get('configured_at') or '-'}\n"
                              f"节点名称：{acc.get('display_name') or '-'}    备注：{acc.get('note') or '-'}")
        elif state=="pending_confirm":
            self.info.setText("配置状态：待确认——本机存在多个历史账号，任务执行已暂停。\n请在下方列表中选定唯一节点 wxid 后恢复执行。")
        else:
            self.info.setText("配置状态：未配置——请先配置本机唯一节点 wxid。\n未配置节点前，程序不会导入或执行任何任务。")
        # 待确认列表
        pending=(state=="pending_confirm")
        self.pending_label.setVisible(pending); self.pending_table.setVisible(pending)
        rows=self.node.accounts.list_all()
        if pending:
            self.pending_table.setRowCount(len(rows))
            for i,row in enumerate(rows):
                for j,key in enumerate(["id","wxid","display_name","note"]):
                    self.pending_table.setItem(i,j,QTableWidgetItem(str(row[key] if row[key] is not None else "")))
        # 档案六列（0.1.3 显示修复保留：先按列判断再映射两态）
        self.table.setRowCount(len(rows))
        keys=["id","wxid","display_name","enabled","note","instance_tag"]
        for i,row in enumerate(rows):
            for j,key in enumerate(keys):
                text=("启用" if row["enabled"] else "停用") if key=="enabled" else str(row[key] or "")
                self.table.setItem(i,j,QTableWidgetItem(text))
    def selected_id(self,table=None):
        table=table if table is not None else self.table
        r=table.currentRow()
        return int(table.item(r,0).text()) if r>=0 and table.item(r,0) else None
    def configure_node(self):
        """首次配置（仅未配置状态允许；服务层原子拒绝并发/重复配置）。"""
        dlg=NodeEditDialog(self)
        if dlg.exec():
            try:
                self.node.configure(**dlg.values()); self.refresh()
                QMessageBox.information(self,"配置成功","唯一节点 wxid 已配置并持久化保存。")
            except Exception as e: QMessageBox.warning(self,"无法配置",str(e))
    def change_node(self):
        """修改节点 wxid：二次确认后由服务层原子修改并清扫不匹配未完成任务。"""
        node=self.node.get_node()
        dlg=NodeEditDialog(self,node)
        if not dlg.exec(): return
        values=dlg.values()
        confirm=QMessageBox.question(self,"确认修改节点",
            f"确定将本机节点 wxid 修改为「{values['wxid']}」吗？\n\n"
            "修改期间禁止启动新的发送；正在发送的任务将等待其安全完成，"
            "等待超时且执行者已失联的转入「待核验任务」等人工核验（不会自动重发）；"
            "若执行者仍存活且延长等待后仍未完成，本次修改将被安全取消（配置不变，稍后可重试）。\n"
            "修改后：与新节点不匹配的待执行/等待重试任务将停止执行（置为失败，历史记录保留不删除）。",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if confirm!=QMessageBox.Yes: return
        try:
            result=self.node.change_node(values["wxid"],display_name=values["display_name"],
                                         note=values["note"]); self.refresh()
            QMessageBox.information(self,"节点已修改",
                f"节点已修改为 {result['node']['wxid']}。\n已重新校验未完成任务：停止执行 {result['swept']} 条不匹配任务（历史记录未删除）。")
        except Exception as e: QMessageBox.warning(self,"无法修改",str(e))
    def edit_info(self):
        """修改当前节点名称/备注（不改 wxid，不绕过单节点限制）。"""
        node=self.node.get_node()
        acc=self.node.accounts.repo.find_by_wxid(node.get("wxid") or "") or {}
        dlg=NodeEditDialog(self,{**node,**acc})
        if dlg.exec():
            try:
                values=dlg.values()
                self.node.update_node_info(values["display_name"],values["note"]); self.refresh()
            except Exception as e: QMessageBox.warning(self,"无法保存",str(e))
    def confirm_pending(self):
        """待确认状态：用户从历史账号中明确选定唯一节点（不擅选）。"""
        aid=self.selected_id(self.pending_table)
        if not aid:
            QMessageBox.information(self,"请先选择","请在待确认列表中选中一条历史账号，再点击确认选定节点。"); return
        row=self.node.accounts.repo.get(aid)
        confirm=QMessageBox.question(self,"确认选定节点",
            f"确定选定「{row['wxid']}」为本机唯一节点吗？\n其余历史账号将停用保留（不会删除）。",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if confirm!=QMessageBox.Yes: return
        try:
            self.node.confirm_pending(aid); self.refresh()
            QMessageBox.information(self,"已选定节点","唯一节点已确认，任务执行已恢复。")
        except Exception as e: QMessageBox.warning(self,"无法确认",str(e))
    def toggle_enabled(self):
        """档案启停（单节点约束：当前节点不可停用；待确认期间禁止启停）。"""
        aid=self.selected_id()
        if not aid: return
        row=self.node.accounts.repo.get(aid)
        try: self.node.set_account_enabled(aid,not row["enabled"]); self.refresh()
        except Exception as e: QMessageBox.warning(self,"操作失败",str(e))

class SendLogDialog(QDialog):
    """发送日志查看：全部或选中任务；日志与任务执行记录（attempt 第几次尝试）关联。"""
    def __init__(self,parent,repo,task_id=None):
        super().__init__(parent)
        self.setWindowTitle(f"发送日志{'（任务 '+str(task_id)+'）' if task_id else '（全部任务）'}")
        self.resize(860,460)
        layout=QVBoxLayout(self)
        hint=QLabel("发送记录如实标注模拟/真实发送。「尝试」为该任务的第几次执行。")
        hint.setStyleSheet("color:#9b5b00;background:#fff3d8;padding:8px"); layout.addWidget(hint)
        logs=repo.list_send_logs(task_id)
        table=QTableWidget(len(logs),6)
        table.setHorizontalHeaderLabels(["日志ID","任务ID","结果","尝试","详情","时间"])
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        for i,log in enumerate(logs):
            values=[log["id"],log["task_id"],"成功" if log["success"] else "失败",
                    log["attempt"] if log["attempt"] is not None else "-",log["detail"],log["created_at"]]
            for j,v in enumerate(values): table.setItem(i,j,QTableWidgetItem(str(v if v is not None else "")))
        table.resizeColumnsToContents(); layout.addWidget(table)
        close=QPushButton("关闭"); close.clicked.connect(self.accept); layout.addWidget(close)

class ExecutionLogDialog(QDialog):
    """执行记录查看（0.1.5）：任务每次实际发送的唯一执行记录与核验历史。"""
    def __init__(self,parent,repo,task_id):
        super().__init__(parent)
        self.setWindowTitle(f"执行记录（任务 {task_id}）"); self.resize(900,480)
        layout=QVBoxLayout(self)
        hint=QLabel("每次实际发送对应唯一执行记录（任务ID+执行序号幂等防重）。模拟/真实发送如实标注；"
                    "真实发送结果不确定时进入待人工核验，绝不自动重发。")
        hint.setStyleSheet("color:#9b5b00;background:#fff3d8;padding:8px"); layout.addWidget(hint)
        execs=repo.list_executions(task_id)
        table=QTableWidget(len(execs),9)
        table.setHorizontalHeaderLabels(["执行ID","任务ID","外部任务ID","执行次数","节点wxid","节点版本",
                                         "状态","详情","开始时间"])
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        exec_status={"authorized":"已授权","sending":"发送中","succeeded":"已成功",
                     "failed":"已失败","needs_review":"待人工核验","aborted":"已中止",
                     "simulated":"已模拟发送","retry_wait":"等待重试"}
        for i,e in enumerate(execs):
            values=[e["id"],e["task_id"],e["external_task_id"] or "-",e["attempt"],e["node_wxid"],
                    e["node_version"],exec_status.get(e["status"],e["status"]),e["detail"],e["started_at"]]
            for j,v in enumerate(values): table.setItem(i,j,QTableWidgetItem(str(v if v is not None else "")))
        table.resizeColumnsToContents(); layout.addWidget(table)
        reviews=repo.list_review_logs(task_id)
        layout.addWidget(QLabel(f"人工核验记录（{len(reviews)} 条，含时间/操作/结果/原因）"))
        rtable=QTableWidget(len(reviews),5)
        rtable.setHorizontalHeaderLabels(["核验ID","操作","结果","原因","时间"])
        rtable.setEditTriggers(QTableWidget.NoEditTriggers)
        action_labels={"confirm_sent":"确认已发送","confirm_not_sent":"确认未发送并重新入队"}
        for i,r in enumerate(reviews):
            values=[r["id"],action_labels.get(r["action"],r["action"]),r["result"],r["reason"],r["created_at"]]
            for j,v in enumerate(values): rtable.setItem(i,j,QTableWidgetItem(str(v if v is not None else "")))
        rtable.resizeColumnsToContents(); layout.addWidget(rtable)
        close=QPushButton("关闭"); close.clicked.connect(self.accept); layout.addWidget(close)

class ReviewDialog(QDialog):
    """待核验任务管理（0.1.5 P1）。

    显示 8 列：任务ID/外部任务ID/节点wxid/群名称/计划发送时间/最近执行时间/
    最后错误或不确定原因/当前核验状态。
    操作：确认已发送（记成功不重发）、确认未发送并重新入队、查看执行日志。
    所有人工操作均二次确认 + 必填核验原因，服务层单事务写核验日志。
    """
    def __init__(self,parent,repo):
        super().__init__(parent); self.repo=repo; self.review=ReviewService(repo)
        self.setWindowTitle("待核验任务管理"); self.resize(1080,520)
        layout=QVBoxLayout(self)
        hint=QLabel("以下任务的实际发送结果无法确认（执行超时/异常中断/节点修改等待超时）。"
                    "调度器不会自动重发；请人工核实企业微信客户端后选择处理方式。"
                    "宁可等待核验，也不冒险重复发送。")
        hint.setStyleSheet("color:#9b5b00;background:#fff3d8;padding:8px"); layout.addWidget(hint)
        self.table=QTableWidget(0,8)
        self.table.setHorizontalHeaderLabels(["任务ID","外部任务ID","节点wxid","群名称","计划发送时间",
                                              "最近执行时间","最后错误/不确定原因","核验状态"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.table)
        bar=QHBoxLayout()
        for label,slot in [("确认已发送",self.confirm_sent),("确认未发送并重新入队",self.confirm_not_sent),
                           ("查看执行日志",self.view_logs),("刷新",self.refresh),("关闭",self.accept)]:
            b=QPushButton(label); b.clicked.connect(slot); bar.addWidget(b)
        layout.addLayout(bar); self.refresh()
    def refresh(self):
        rows=self.review.list_pending()
        self.table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            reason=row.get("review_reason") or row.get("last_error") or ""
            values=[row["id"],row.get("external_task_id") or "-",row["wxid"],row["group_name"],
                    row["scheduled_at"],row.get("last_execution_at") or "-",reason,"待人工核验"]
            for j,v in enumerate(values):
                self.table.setItem(i,j,QTableWidgetItem(str(v if v is not None else "")))
        self.table.resizeColumnsToContents()
    def selected_id(self):
        r=self.table.currentRow()
        return int(self.table.item(r,0).text()) if r>=0 and self.table.item(r,0) else None
    def _ask_reason(self,title,prompt):
        reason,ok=QInputDialog.getText(self,title,prompt)
        if not ok: return None
        reason=reason.strip()
        if not reason:
            QMessageBox.warning(self,"原因必填","核验原因不能为空：请填写核实依据（将写入核验日志）。")
            return None
        return reason
    def confirm_sent(self):
        tid=self.selected_id()
        if not tid:
            QMessageBox.information(self,"请先选择","请先选中一条待核验任务。"); return
        if QMessageBox.question(self,"二次确认：确认已发送",
            f"确定任务 {tid} 的消息【已经发送成功】吗？\n\n"
            "确认后记录成功结果（终态），程序不会再发送该任务。\n"
            "请务必先在企业微信客户端核实消息确实已发出。",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes: return
        reason=self._ask_reason("确认已发送","请填写核验原因（例如：已在企业微信客户端看到该消息）：")
        if reason is None: return
        try:
            ok=self.review.confirm_sent(tid,reason)
            if ok: QMessageBox.information(self,"核验完成",f"任务 {tid} 已确认发送成功，记录终态，不再重发。")
            else: QMessageBox.warning(self,"状态已变化",f"任务 {tid} 已不处于待核验状态（可能已被处理），请刷新。")
            self.refresh()
        except Exception as e: QMessageBox.warning(self,"核验失败",str(e))
    def confirm_not_sent(self):
        tid=self.selected_id()
        if not tid:
            QMessageBox.information(self,"请先选择","请先选中一条待核验任务。"); return
        if QMessageBox.question(self,"二次确认：确认未发送",
            f"确定任务 {tid} 的消息【没有发送出去】吗？\n\n"
            "确认后任务重新入队，将按正常调度再次执行（仍须与本机节点 wxid 精确匹配）。\n"
            "请务必先在企业微信客户端核实消息确实未发出，避免重复发送。",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes: return
        reason=self._ask_reason("确认未发送","请填写核验原因（例如：已在企业微信客户端确认无该消息）：")
        if reason is None: return
        try:
            ok=self.review.confirm_not_sent(tid,reason)
            if ok: QMessageBox.information(self,"核验完成",f"任务 {tid} 已确认未发送，重新入队等待执行。")
            else: QMessageBox.warning(self,"状态已变化",f"任务 {tid} 已不处于待核验状态（可能已被处理），请刷新。")
            self.refresh()
        except Exception as e: QMessageBox.warning(self,"核验失败",str(e))
    def view_logs(self):
        tid=self.selected_id()
        if not tid:
            QMessageBox.information(self,"请先选择","请先选中一条待核验任务。"); return
        ExecutionLogDialog(self,self.repo,tid).exec()

class SettingsDialog(QDialog):
    """同步间隔与失败重试设置（写入 app_settings，立即生效）。"""
    def __init__(self,parent,settings:SettingsService):
        super().__init__(parent); self.settings=settings
        self.setWindowTitle("同步与重试设置"); self.resize(420,220)
        form=QFormLayout(self)
        self.interval=QSpinBox(); self.interval.setRange(MIN_SYNC_INTERVAL,MAX_SYNC_INTERVAL)
        self.interval.setSuffix(" 秒"); self.interval.setValue(settings.get_sync_interval())
        self.retries=QSpinBox(); self.retries.setRange(0,10); self.retries.setSuffix(" 次")
        self.retries.setValue(settings.get_max_retries())
        form.addRow("自动同步间隔",self.interval); form.addRow("失败最大重试次数",self.retries)
        hint=QLabel("最大重试次数不含第一次执行：设为 n 时总执行次数最多为 1+n。\n重试等待时间按次数线性递增（第 n 次重试等待 n×60 秒）。\n重试次数为 0 表示失败后不重试（仅执行一次）。")
        hint.setStyleSheet("color:#555;padding:6px"); form.addRow(hint)
        buttons=QHBoxLayout(); ok=QPushButton("保存"); cancel=QPushButton("取消")
        buttons.addWidget(ok); buttons.addWidget(cancel); form.addRow(buttons)
        ok.clicked.connect(self.accept); cancel.clicked.connect(self.reject)
    def apply(self)->int:
        interval=self.settings.set_sync_interval(self.interval.value())
        self.settings.set_max_retries(self.retries.value())
        return interval

class ApiConfigDialog(QDialog):
    """外部平台 API 配置（0.1.6 TP-016 §3；TP-API-001-R1 真实只读模式）。

    API Key 密码形式显示；旧版测试连接语义保留（不伪造成功）；
    自动同步启用/暂停与间隔在此保存；最近同步时间/结果/错误只读展示。
    存储安全（R1）：Key 优先 Windows DPAPI 加密落盘（当前用户范围）；
    DPAPI 不可用/失败时回退明文并在保存提示中明示风险（不把掩码说成加密）。
    """
    def __init__(self,parent,api_config:ApiConfigService,settings:SettingsService):
        super().__init__(parent); self.api=api_config; self.settings=settings
        self.setWindowTitle("外部平台配置"); self.resize(560,460)
        layout=QVBoxLayout(self)
        hint=QLabel("支持模拟平台与真实平台只读模式（hnwb.net OpenAPI，本阶段仅读取、不发送、不回写）。\n"
                    "API Key 以密码形式显示，不写入日志；本地存储优先 Windows DPAPI 加密（当前用户范围），"
                    "加密不可用时回退明文并明确提示风险。真实平台默认地址：https://www.hnwb.net/openapi")
        hint.setStyleSheet("color:#9b5b00;background:#fff3d8;padding:8px"); layout.addWidget(hint)
        form=QFormLayout()
        self.base_url=QLineEdit(); self.base_url.setPlaceholderText("https://www.hnwb.net/openapi（真实平台）或模拟平台地址")
        self.api_key=QLineEdit(); self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setPlaceholderText("API Key（密码显示，不进日志）")
        form.addRow("API 服务地址",self.base_url); form.addRow("API Key",self.api_key)
        self.auto_sync=QCheckBox("启用自动同步")
        self.interval=QSpinBox(); self.interval.setRange(MIN_SYNC_INTERVAL,MAX_SYNC_INTERVAL)
        self.interval.setSuffix(" 秒"); self.interval.setValue(settings.get_sync_interval())
        form.addRow("自动同步",self.auto_sync); form.addRow("同步间隔",self.interval)
        layout.addLayout(form)
        self.status_label=QLabel(); self.status_label.setStyleSheet("color:#174a78;background:#e8f1fb;padding:8px")
        self.status_label.setWordWrap(True); layout.addWidget(self.status_label)
        bar=QHBoxLayout()
        for label,slot in [("保存配置",self.save_config),("清空配置",self.clear_config),
                           ("测试连接",self.test_connection),("关闭",self.accept)]:
            b=QPushButton(label); b.clicked.connect(slot); bar.addWidget(b)
        layout.addLayout(bar); self.refresh()
    def refresh(self):
        config=self.api.get_config()
        self.base_url.setText(config.get("base_url") or "")
        self.api_key.setText(config.get("api_key") or "")
        self.auto_sync.setChecked(bool(config.get("auto_sync_enabled",True)))
        state={"unconfigured":"未配置","mock_only":"仅模拟（无真实接口资料）",
               "real_configured":"真实平台已配置（只读，未验证连接）",
               "connected_verified":"真实平台连接已验证（只读）"}.get(
            config.get("connection_state"),config.get("connection_state") or "未配置")
        last_at=config.get("last_sync_at") or "尚未同步"
        result=config.get("last_sync_result")
        result_text=(f"新增 {result.get('inserted',0)} / 跳过 {result.get('skipped',0)} / 失败 {result.get('failed',0)}"
                     if isinstance(result,dict) else "尚未同步")
        error=config.get("last_sync_error") or "无"
        key_note=""
        if config.get("key_decrypt_failed"):
            key_note="\n密钥解密失败（可能更换了 Windows 用户或电脑）：请重新填写 API Key。"
        elif config.get("api_key") and not config.get("key_encrypted"):
            key_note="\n密钥当前为明文存储（DPAPI 不可用，风险已标注）：请勿在共用电脑填写真实密钥。"
        self.status_label.setText(f"连接状态：{state}\n最近同步时间：{last_at}\n最近同步结果：{result_text}\n最近同步错误：{error}{key_note}")
    def save_config(self):
        try:
            saved=self.api.save_config(self.base_url.text(),self.api_key.text())
            self.api.set_auto_sync_enabled(self.auto_sync.isChecked())
            self.settings.set_sync_interval(self.interval.value())
            self.refresh()
            if saved.get("api_key") and saved.get("key_encrypted"):
                key_note="API Key 已通过 Windows DPAPI 加密保存（仅当前 Windows 用户可解密）。"
            elif saved.get("api_key"):
                key_note=("风险提示：DPAPI 加密不可用，API Key 当前为明文保存在本地数据库。"
                          "请勿在共用电脑填写真实密钥；界面掩码不等于加密。")
            else:
                key_note="尚未填写 API Key：同步使用内置模拟示例数据。"
            QMessageBox.information(self,"配置已保存","API 配置已保存到本地（重启后保留）。\n"+key_note)
        except Exception as e: QMessageBox.warning(self,"无法保存",str(e))
    def clear_config(self):
        if QMessageBox.question(self,"确认清空","确定清空 API 地址与 API Key 吗？\n（自动同步开关与历史同步结果保留）",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes: return
        self.api.clear_config(); self.refresh()
    def test_connection(self):
        result=self.api.test_connection()
        QMessageBox.information(self,"连接测试（未发起真实请求）",result["message"])

class TaskGroupDialog(QDialog):
    """API 任务群配置（0.1.6 TP-016 §5）。

    默认群名可配置/修改/启用停用；外部原始群名与实际企微群名严格区分，
    映射规则缺失时安全处理（不自动等同）。映射管理界面为后续阶段预留。
    """
    def __init__(self,parent,task_group:TaskGroupService):
        super().__init__(parent); self.groups=task_group
        self.setWindowTitle("API 任务群配置"); self.resize(520,320)
        layout=QVBoxLayout(self)
        hint=QLabel("外部平台原始群名称 ≠ 实际企业微信群名称：导入时原始群名原样保留。\n"
                    "没有明确映射规则时，程序不会自动把两者当作同一个名称（映射功能后续阶段实现）。\n"
                    "任务执行前仍必须通过本机节点 wxid 精确匹配。")
        hint.setStyleSheet("color:#9b5b00;background:#fff3d8;padding:8px"); layout.addWidget(hint)
        form=QFormLayout()
        self.group_name=QLineEdit(); self.group_name.setPlaceholderText("默认 API 任务群名称")
        self.enabled=QCheckBox("启用任务群配置")
        form.addRow("默认群名称",self.group_name); form.addRow("启用状态",self.enabled)
        layout.addLayout(form)
        self.resolve_label=QLabel(); self.resolve_label.setStyleSheet("color:#174a78;padding:6px")
        self.resolve_label.setWordWrap(True); layout.addWidget(self.resolve_label)
        bar=QHBoxLayout()
        for label,slot in [("保存",self.save),("关闭",self.accept)]:
            b=QPushButton(label); b.clicked.connect(slot); bar.addWidget(b)
        layout.addLayout(bar); self.refresh()
    def refresh(self):
        config=self.groups.get_config()
        self.group_name.setText(config.get("default_group_name") or "")
        self.enabled.setChecked(bool(config.get("enabled")))
        mapped,status=self.groups.resolve_group(config.get("default_group_name") or "")
        status_text={"mapped":"已有明确映射","unmapped":"映射规则缺失（安全处理：不自动等同实际企微群名）",
                     "disabled":"配置已停用"}.get(status,status)
        self.resolve_label.setText(f"当前映射状态：{status_text}\n映射结果：{mapped or '（无，保留外部原始群名）'}")
    def save(self):
        self.groups.set_group_name(self.group_name.text())
        self.groups.set_enabled(self.enabled.isChecked())
        self.refresh()
        QMessageBox.information(self,"已保存","API 任务群配置已保存（重启后保留）。")

class MainWindow(QMainWindow):
    # GUI 线程发出的触发信号：跨线程连接到 worker.run_once 时自动使用队列连接
    trigger_schedule=Signal()
    trigger_sync=Signal()
    trigger_platform_query=Signal()  # TP-API-001-R1：平台只读查询触发（类级声明）

    def __init__(self, repo):
        super().__init__(); self.repo=repo
        self.settings=SettingsService(repo)
        self.account_service=AccountService(AccountRepository(repo.db))
        # 0.1.4：唯一节点服务贯穿任务服务/调度/同步（同一实例，规则一致）
        self.node_service=NodeService(repo.db,accounts=self.account_service)
        self.service=TaskService(repo,node_service=self.node_service)
        # TP-CALLBACK-001/TP-NOTIFY-001：内部事件总线（缺省关闭注入范式——调度/同步
        # 未传 events 时行为零变化；此处显式注入后，事件仅驱动通知服务落库）
        self.events=EventBus()
        self.scheduler=TaskScheduler(repo,account_service=self.account_service,settings=self.settings,
                                     node_service=self.node_service,events=self.events)
        # 0.1.6：外部平台 API 配置与 API 任务群配置（本地持久化，重启保留）
        # TP-API-001-R2（用户要求1/2/7）：双平台独立配置/连接状态/群映射命名空间。
        # self.api_config / self.group_mapping 保持指向 hnwb（既有调用与测试零变化）。
        self.api_configs={PLATFORM_HNWB:ApiConfigService(repo,PLATFORM_HNWB),
                          PLATFORM_SXJOB:ApiConfigService(repo,PLATFORM_SXJOB)}
        self.api_config=self.api_configs[PLATFORM_HNWB]
        # TP-UI-003：工作台只读数据服务（统计/任务列表/详情账簿/平台状态/系统状态/事件日志）。
        # UI 不拼 SQL：全部取数经 WorkbenchService → repository 只读方法。
        self.workbench=WorkbenchService(repo,node_service=self.node_service,api_configs=self.api_configs)
        # TP-LIC-001：软件授权服务（本地校验，服务器未部署→签发为模拟；只读状态不落库）
        self.license_service=LicenseService(repo)
        # TP-SET-001：统一配置门面（校验/掩码/审计；存储复用各既有服务键，不建平行体系）
        self.config=ConfigService(repo,settings=self.settings,node=self.node_service,
                                  api_configs=self.api_configs)
        self.task_group=TaskGroupService(repo)
        # TP-API-001-R1：外部群标识（chat_id）映射与群列表/标签缓存服务
        # R2：两平台外部群映射分别存储（external_group_mapping[_sxjob]），不能混用
        self.group_mappings={p:GroupMappingService(repo,p) for p in SUPPORTED_PLATFORMS}
        self.group_mapping=self.group_mappings[PLATFORM_HNWB]
        # TP-API-001 / R1：按 API 配置选择数据源——模拟模式配置地址+Key 用
        # HttpMockApiAdapter；真实模式配置地址+Key 用 RealApiAdapter（只读）；
        # 否则回退内置 MockTaskAdapter（示例数据，不连接任何外部平台）。
        # R2：每平台独立 SyncService；sxjob 未配置时 adapter=None（不回落模拟数据冒充）。
        self.sync=SyncService(repo, adapter=self._build_sync_adapter(), node_service=self.node_service,
                              api_config=self.api_config, task_group=self.task_group,
                              events=self.events)
        self.sync_services={PLATFORM_HNWB:self.sync,
                            PLATFORM_SXJOB:SyncService(repo,adapter=self._build_sync_adapter(PLATFORM_SXJOB),
                                                       node_service=self.node_service,
                                                       api_config=self.api_configs[PLATFORM_SXJOB],
                                                       task_group=self.task_group,
                                                       events=self.events)}
        # TP-NOTIFY-001：通知服务订阅事件总线（只写 SQLite，UI 定时器轮询展示，
        # 回调异常全隔离，通知失败不影响任务执行）
        self.notify=NotificationService(repo,bus=self.events)
        self._license_state=None  # 授权状态迁移检测（用于 license.state_changed 发布）
        self._sync_adapter_sig=self._sync_adapter_signature()
        self._sync_adapter_sigs={PLATFORM_SXJOB:self._sync_adapter_signature(PLATFORM_SXJOB)}
        self._last_sync_summary="尚未同步"; self._last_schedule_summary="尚未运行"
        self._manual_sync_pending=False
        self.setWindowTitle(f"TaskPilot - 开发测试版 {APP_VERSION}")
        self.setWindowIcon(self._app_icon())
        self.resize(1440, 960)
        self.setMinimumSize(1120, 760)
        apply_theme(self)  # TP-UI-001：统一主题（styles/theme.py 唯一来源）
        # ---- 既有控件：属性/信号保持兼容，由对应页面组装布局 ----
        self.auto_sync_button=QPushButton(); self.auto_sync_button.clicked.connect(self.toggle_auto_sync)
        self.status_filter=QComboBox(); self.status_filter.addItem("全部","")
        for value,label in STATUS_LABELS.items(): self.status_filter.addItem(label,value)
        self.status_filter.currentIndexChanged.connect(self.refresh)
        self.group_search=QLineEdit(); self.group_search.setPlaceholderText("按群名称模糊搜索")
        self.group_search.textChanged.connect(self.refresh)
        self.wxid_search=QLineEdit(); self.wxid_search.setPlaceholderText("按账号标识模糊搜索")
        self.wxid_search.textChanged.connect(self.refresh)
        self.external_search=QLineEdit(); self.external_search.setPlaceholderText("按任务标题/外部编号搜索")
        self.external_search.textChanged.connect(self.refresh)
        # 0.1.6：前 8 列列序保持不变（兼容既有界面约定），追加外部任务展示列
        # R2 用户要求3：追加第13列「平台来源」（前12列列序/内容零变化）
        self.table=QTableWidget(0,13); self.table.setHorizontalHeaderLabels(["ID","账号 wxid","群名称","消息内容","计划时间","状态","重试次数","来源","显示名称","外部任务ID","同步时间","外部状态","平台来源"]); self.table.setSelectionBehavior(QTableWidget.SelectRows); self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        self.sync_status=QLabel(); self.schedule_status=QLabel()
        # ---- TP-UI-001 统一壳：左侧导航 + 顶部状态栏 + 中央页面堆栈 ----
        # 页面共享同一 repo 实例（db.transaction() 每次独立短连接），切换页面不新建连接/线程
        self._ui_settings=load_ui_settings(repo)
        self._force_quit=False
        self.sidebar=Sidebar(); self.topbar=TopBar(); self.stack=QStackedWidget()
        # TP-UI-003 §4/§6-11：堆栈不把各页最小尺寸之和传播给主窗口（否则窗口被撑到
        # 1072×1123 无法缩小，窄窗抽屉模式不触发）；页面内部自行滚动/切抽屉保证可读。
        self.stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.pages={"dashboard":DashboardPage(self),"tasks":TaskPage(self),
                    "schedule":SchedulePage(self),"groups":GroupPage(self),
                    "sync":SyncPage(self),"history":HistoryPage(self),
                    "review":ReviewPage(self),"node":NodePage(self),
                    "license":LicensePage(self),"settings":SettingsPage(self)}
        for page in self.pages.values(): self.stack.addWidget(page)
        self.dashboard_page=self.pages["dashboard"]; self.task_page=self.pages["tasks"]
        self.sync_page=self.pages["sync"]; self.settings_page=self.pages["settings"]
        self.sidebar.page_selected.connect(self.switch_page)
        self.topbar.minimize_requested.connect(self.minimize_to_tray)
        self.topbar.notification_requested.connect(self._open_notification_center)  # TP-NOTIFY-001
        self.dashboard_page.task_detail_requested.connect(self.show_task_detail)
        central=QWidget(); self.setCentralWidget(central)
        root=QHBoxLayout(central); root.setContentsMargins(0,0,0,0); root.setSpacing(0)
        root.addWidget(self.sidebar)
        workspace=QWidget(); workspace.setObjectName("Workspace")
        wl=QVBoxLayout(workspace); wl.setContentsMargins(0,0,0,0); wl.setSpacing(0)
        wl.addWidget(self.topbar); wl.addWidget(self.stack,1)
        # TP-UI-STD-002：底部固定操作栏（6 按钮全显，工作台底部控制栏同步复用）
        self._build_bottom_bar(wl)
        root.addWidget(workspace,1)
        self._init_tray()
        self.stack.setCurrentWidget(self.dashboard_page); self.sidebar.set_current("dashboard")
        self._update_status_labels(); self._update_node_status()
        # 0.1.4：启动即检查节点配置，未配置/待确认明显提示（调度入口另有门控双保险）
        QTimer.singleShot(0,self._check_node_on_startup)
        # 后台线程：调度与同步各一个常驻 QThread worker，GUI 只发触发信号、经队列信号收结果
        self.scheduler_worker=SchedulerWorker(self.scheduler)
        # R2 用户要求8：附加平台在同一 worker 线程串行执行，单平台故障不影响其余平台
        self.sync_worker=SyncWorker(self.sync,extra_services={PLATFORM_SXJOB:self.sync_services[PLATFORM_SXJOB]})
        self.scheduler_runner=BackgroundRunner(self.scheduler_worker,self)
        self.sync_runner=BackgroundRunner(self.sync_worker,self)
        self.trigger_schedule.connect(self.scheduler_worker.run_once)
        self.trigger_sync.connect(self.sync_worker.run_once)
        self.scheduler_worker.finished.connect(self.on_schedule_done)
        self.scheduler_worker.failed.connect(self.on_schedule_error)
        self.scheduler_worker.skipped.connect(lambda: self._set_schedule_summary("上一轮未结束，本轮跳过"))
        self.sync_worker.finished.connect(self.on_sync_done)
        self.sync_worker.failed.connect(self.on_sync_error)
        self.sync_worker.skipped.connect(self.on_sync_skipped)
        # TP-API-001-R1：平台只读查询常驻线程（连接探测/外部群拉取/职位消息生成）
        # 同一线程串行执行，页面切换不重复创建；GUI 只发触发信号、经队列信号收结果
        self.platform_worker=PlatformQueryWorker()
        self.platform_runner=BackgroundRunner(self.platform_worker,self)
        self.trigger_platform_query.connect(self.platform_worker.run_once)
        self.platform_worker.finished.connect(self._on_platform_query_done)
        self.platform_worker.failed.connect(self._on_platform_query_error)
        self.platform_worker.skipped.connect(self._on_platform_query_skipped)
        self._platform_query_handler=None
        self._platform_query_pending=False
        # 调度定时器：每 5 秒触发一次后台扫描（GUI 线程仅发信号，不执行耗时逻辑）
        self.schedule_timer=QTimer(self); self.schedule_timer.setInterval(5000)
        self.schedule_timer.timeout.connect(self.trigger_schedule.emit); self.schedule_timer.start()
        # 模拟自动同步定时器：间隔可配置（app_settings，默认 30 秒），数据源为 Mock 适配器
        # 0.1.6：按 API 配置中的自动同步开关决定启动/暂停（默认启用，保持旧行为）
        self.sync_timer=QTimer(self); self.sync_timer.setInterval(self.settings.get_sync_interval()*1000)
        self.sync_timer.timeout.connect(self.trigger_sync.emit)
        _sx_cfg=self.api_configs[PLATFORM_SXJOB].get_config()
        if (self.api_config.get_config().get("auto_sync_enabled",True)
                or (_sx_cfg.get("auto_sync_enabled",False)
                    and self.sync_services[PLATFORM_SXJOB].adapter is not None)):
            self.sync_timer.start()
        # TP-NOTIFY-001：通知轮询定时器（每 3 秒取 pending 通知→托盘气泡+刷新铃铛徽标；
        # UI 主线程轮询，SQLite 短事务读取，不跨线程触碰 Qt 对象）
        self.notify_timer=QTimer(self); self.notify_timer.setInterval(3000)
        self.notify_timer.timeout.connect(self._poll_notifications); self.notify_timer.start()
        self._update_auto_sync_button()
        self.refresh()
        self.dashboard_page.refresh()

    # ---- 状态提示 ----
    def _set_sync_summary(self,text): self._last_sync_summary=text; self._update_status_labels()
    def _set_schedule_summary(self,text): self._last_schedule_summary=text; self._update_status_labels()
    def _sync_source_text(self):
        """TP-API-001-R1/R2：数据源描述按各平台适配器如实区分（模拟≠真实）。"""
        parts=[]
        adapter=getattr(self.sync,"adapter",None)
        if adapter is not None and not getattr(adapter,"simulated",True):
            parts.append("真实只读 hnwb.net")
        else:
            parts.append("模拟数据源")
        sx=getattr(self.sync_services.get(PLATFORM_SXJOB),"adapter",None) if getattr(self,"sync_services",None) else None
        if sx is not None:
            parts.append("真实只读 sxjob.net")
        text=" + ".join(parts)
        return text+"（本阶段不发送）" if len(parts)>1 else text
    def _update_status_labels(self):
        real_send = bool(self.settings.get_real_send())
        self.sync_status.setText(f"同步状态：{self._last_sync_summary}（间隔 {self.settings.get_sync_interval()} 秒，{self._sync_source_text()}）")
        self.schedule_status.setText(f"调度状态：{self._last_schedule_summary}（每 5 秒后台扫描，{'真实发送' if real_send else '模拟发送'}）")
        self._refresh_topbar()
    def _refresh_topbar(self):
        """TP-UI-001：顶部状态栏从真实服务读取节点/同步状态（企微登录固定标注未接入）。"""
        if getattr(self,"topbar",None) is None: return
        node=self.node_service.get_node()
        config=self.api_config.get_config()
        self.topbar.refresh(node["state"],node.get("wxid") or "",
                            bool(config.get("auto_sync_enabled",True)),
                            config.get("last_sync_at") or "",self.settings.get_sync_interval())
        try: self.topbar.set_send_mode(bool(self.settings.get_real_send()))
        except Exception: pass  # 模式芯片刷新失败不阻塞主界面
        # TP-UI-003：双平台连接状态/运行模式/授权标识（真实服务口径，单平台异常不影响另一平台展示）
        if getattr(self,"workbench",None) is not None:
            try: self.topbar.refresh_platforms(self.workbench.get_platform_states())
            except Exception: pass  # 顶栏降级不阻塞主界面；平台页内仍如实展示状态与错误
        self._refresh_license_badges()

    def _refresh_license_badges(self):
        """TP-LIC-001：侧栏授权卡/顶栏授权芯片显示真实校验状态（只读，不伪造）。"""
        if getattr(self,"license_service",None) is None: return
        try: st=self.license_service.status(persist=False)
        except Exception: return
        # TP-NOTIFY-001：授权状态迁移→发布 license.state_changed（仅变化时发一次，
        # 高频刷新不刷屏）；同日到期预警由 check_license_reminder 按日去重。
        new_state=st.get("reason") or ("ok" if st.get("licensed") else "")
        if getattr(self,"_license_state",None) is not None and new_state and new_state!=self._license_state:
            try: publish_license_state_change(self.events,self._license_state,new_state)
            except Exception: pass  # 通知旁路失败不影响授权徽章展示
        if new_state: self._license_state=new_state
        try: self.notify.check_license_reminder(st)
        except Exception: pass
        if st.get("mode")=="placeholder":
            title,date_text,days_text=("开发测试版","授权状态：占位模式","未配置校验密钥，本版本不校验授权")
        elif st.get("licensed"):
            exp=st.get("expires_at")
            if st.get("offline_grace"):
                title,date_text,days_text=("已授权（模拟）","授权状态：离线宽限中","复验期限已过，7 天宽限内有效，需尽快重新激活")
            else:
                left=None
                if exp:
                    try:
                        from datetime import datetime
                        from ..time_utils import business_now, STORAGE_FORMAT
                        d=datetime.strptime(exp,STORAGE_FORMAT)-business_now().replace(tzinfo=None)
                        left=max(d.days,0)
                    except ValueError: pass
                title="已授权（模拟）"
                date_text=("授权状态：有效 · 至 %s"%exp[:10]) if exp else "授权状态：有效（长期）"
                days_text=("剩余约 %d 天 · 签发为模拟，服务器未部署"%left) if left is not None else "签发为模拟，服务器未部署"
        else:
            title,date_text,days_text=("未激活","授权状态：未激活","请在「软件授权」页激活（模拟签发）")
        try:
            self.sidebar.set_license_info(title=title,date_text=date_text,days_text=days_text)
        except Exception: pass
        try:
            self.topbar.license_chip.setToolTip(st.get("message") or st.get("reason") or "")
        except Exception: pass
    # ---- TP-NOTIFY-001：通知展示（UI 主线程轮询，不跨线程触碰 Qt） ----
    def _poll_notifications(self):
        """取 pending 通知按渠道弹出托盘气泡，并刷新铃铛未读徽标。"""
        if getattr(self,"notify",None) is None: return
        try: rows=self.notify.poll_pending()
        except Exception: rows=[]
        for r in rows:
            if "system_tray" not in (r.get("channels") or []): continue
            if not (self.tray is not None and self.tray.isVisible()): continue
            level=r.get("event_level")
            icon=(QSystemTrayIcon.Critical if level=="error"
                  else QSystemTrayIcon.Warning if level=="warn"
                  else QSystemTrayIcon.Information)
            try: self.tray.showMessage(r.get("title") or "TaskPilot 通知",
                                       r.get("body") or "",icon,5000)
            except Exception: pass  # 气泡失败不影响徽标与后续通知
        try: self.topbar.set_unread(self.notify.unread_count())
        except Exception: pass
    def _open_notification_center(self):
        """铃铛点击→通知中心（查看即全部标记已读）。"""
        if getattr(self,"notify",None) is None: return
        try: NotificationDialog(self,self.notify).exec()
        except Exception as e: report_error(self,"通知中心打开失败",e)
        try: self.topbar.set_unread(self.notify.unread_count())
        except Exception: pass
    def _update_node_status(self):
        node=self.node_service.get_node()
        if node["state"]=="configured" and node["wxid"]:
            self.statusBar().showMessage(f"本机节点：{node['wxid']}（单机单节点，发送/同步均为模拟）")
        elif node["state"]=="pending_confirm":
            self.statusBar().showMessage("节点待确认：存在多个历史账号，任务执行已暂停，请在节点配置中选定唯一节点")
        else:
            self.statusBar().showMessage("节点未配置：请先在「节点配置」中设置本机唯一节点 wxid（配置前不执行任务）")
        self._refresh_topbar()
        self._refresh_bottom_bar()
    def _check_node_on_startup(self):
        """启动检查：未配置/待确认弹提示引导配置（不阻塞窗口，调度入口已门控）。"""
        node=self.node_service.get_node()
        if node["state"]=="configured" and node["wxid"]: return
        if node["state"]=="pending_confirm":
            QMessageBox.warning(self,"节点待确认",
                "检测到本机存在多个历史账号记录。按单机单节点规则，任务执行已暂停。\n"
                "请打开「节点配置」，从历史账号中明确选定唯一节点 wxid（其余账号停用保留，不会删除）。")
        else:
            QMessageBox.information(self,"请先配置节点",
                "本机尚未配置节点 wxid。按单机单节点规则，配置前不会导入或执行任何任务。\n"
                "请打开「节点配置」完成本机唯一节点 wxid 的配置。")

    # ---- 后台结果回调（队列信号，运行在 GUI 线程） ----
    def on_schedule_done(self,outcomes):
        if outcomes:
            self.refresh()
            ok=sum(1 for o in outcomes if o["success"])
            self._set_schedule_summary(f"[模拟] 本轮处理 {len(outcomes)} 条（成功 {ok}，失败/重试 {len(outcomes)-ok}）")
            self.statusBar().showMessage(f"[模拟] 本轮处理 {len(outcomes)} 条到期任务")
        else:
            self._set_schedule_summary("运行中，本轮无到期任务")
    def on_schedule_error(self,message):
        self._set_schedule_summary(f"执行异常：{message}")
        self.statusBar().showMessage(f"调度异常：{message}")
    def on_sync_done(self,result):
        # TP-API-001-R2：多平台结果（worker 聚合 dict）→ 分平台展示，互不影响；
        # 仅 hnwb 一个平台参与（sxjob 未配置被跳过）时拆回落回旧单平台展示路径，
        # 保持既有界面行为与测试断言零变化。
        if result.get("multi"):
            platforms=result.get("platforms") or {}
            if list(platforms.keys())==[None]:
                result=platforms[None]
            else:
                self._on_multi_sync_done(platforms)
                return
        if result.get("busy"):
            self._set_sync_summary("已有同步进行中，本次跳过（不重复启动）")
            self._set_sync_btn_enabled(True)  # TP-UI-002：跳过分支也要恢复按钮，防永久禁用
            if self._manual_sync_pending:
                self._manual_sync_pending=False
                QMessageBox.information(self,"模拟同步","已有同步任务正在进行，本次手动同步跳过（同一时间不重复启动）。")
            return
        self._set_sync_btn_enabled(True)  # TP-UI-002：同步结束恢复按钮
        is_real=not getattr(getattr(self.sync,"adapter",None),"simulated",True)
        tag="[真实只读同步]" if is_real else "[模拟同步]"
        summary=(f"{tag} 获取 {result.get('fetched',0)}，新增 {result.get('inserted',0)}，变更 {result.get('updated',0)}，跳过 {result.get('skipped',0)}"
                 f"（重复 {result.get('skipped_duplicate',0)}，wxid不匹配 {result.get('skipped_wxid_mismatch',0)}，"
                 f"wxid为空 {result.get('skipped_wxid_empty',0)}），失败 {result.get('failed',0)}")
        self._set_sync_summary(summary)
        if result.get("inserted") or result.get("status_changes") or result.get("updated"): self.refresh()
        self.statusBar().showMessage(summary)
        if getattr(self,"stack",None) is not None and self.stack.currentWidget() is self.sync_page:
            self.sync_page.refresh_status()
        if self._manual_sync_pending:
            self._manual_sync_pending=False
            if is_real:
                QMessageBox.information(self,"真实只读同步结果",
                    f"本次为真实平台只读同步（hnwb.net，仅读取数据，不发送、不回写）。\n新增 {result.get('inserted',0)} 条，"
                    f"跳过 {result.get('skipped',0)} 条（其中 wxid 不匹配 {result.get('skipped_wxid_mismatch',0)} 条、"
                    f"wxid 为空 {result.get('skipped_wxid_empty',0)} 条），失败 {result.get('failed',0)} 条。\n"
                    "仅与本机节点 wxid 完全匹配的任务会被导入。")
            else:
                QMessageBox.information(self,"模拟同步结果",
                    f"本次为模拟同步（Mock 数据源，未连接外部平台）。\n新增 {result.get('inserted',0)} 条，"
                    f"跳过 {result.get('skipped',0)} 条（其中 wxid 不匹配 {result.get('skipped_wxid_mismatch',0)} 条、"
                    f"wxid 为空 {result.get('skipped_wxid_empty',0)} 条），失败 {result.get('failed',0)} 条。\n"
                    "仅与本机节点 wxid 完全匹配的任务会被导入。")
    def on_sync_error(self,message):
        self._set_sync_btn_enabled(True)  # TP-UI-002：异常也要恢复按钮，防永久禁用
        self._set_sync_summary(f"执行异常：{message}")
        self.statusBar().showMessage(f"同步异常：{message}")
        if self._manual_sync_pending:
            self._manual_sync_pending=False
            is_real=not getattr(getattr(self.sync,"adapter",None),"simulated",True)
            QMessageBox.warning(self,"真实只读同步失败" if is_real else "模拟同步失败",message)
    def on_sync_skipped(self):
        """TP-UI-002：worker 层跳过（上一次同步未结束）同样恢复按钮，防手动同步入口卡死。"""
        self._set_sync_btn_enabled(True)
        self._set_sync_summary("上一次同步未结束，本次跳过（不重复启动）")
        if self._manual_sync_pending:
            self._manual_sync_pending=False
            QMessageBox.information(self,"模拟同步","已有同步任务正在进行，本次手动同步跳过（同一时间不重复启动）。")

    def _on_multi_sync_done(self,platforms):
        """TP-API-001-R2：双平台同步结果分别展示（用户要求2/8）。
        单平台异常/失败只在该平台条目内如实标注，不影响其余平台结果展示。"""
        self._set_sync_btn_enabled(True)
        parts=[]; lines=[]; need_refresh=False
        for name,res in platforms.items():
            svc=self.sync if name is None else self.sync_services.get(name)
            adapter=getattr(svc,"adapter",None)
            is_real=adapter is not None and not getattr(adapter,"simulated",True)
            label=(PLATFORM_LABELS.get(name) if name else ("hnwb.net（任务平台）" if is_real else "模拟平台"))
            if res.get("busy"):
                parts.append(f"[{label}] 已有同步进行中，本次跳过")
                lines.append(f"{label}：已有同步进行中，本次跳过（不重复启动）")
                continue
            if res.get("error"):
                parts.append(f"[{label}] 执行异常：{res['error']}")
                lines.append(f"{label}：执行异常 {res['error']}（其余平台不受影响）")
                continue
            tag="[真实只读]" if is_real else "[模拟]"
            parts.append(f"{tag}{label} 获取 {res.get('fetched',0)}，新增 {res.get('inserted',0)}，"
                         f"变更 {res.get('updated',0)}，跳过 {res.get('skipped',0)}，失败 {res.get('failed',0)}")
            lines.append(f"{label}（{'真实只读，不发送、不回写' if is_real else '模拟'}）：获取 {res.get('fetched',0)}，"
                         f"新增 {res.get('inserted',0)}，变更 {res.get('updated',0)}，跳过 {res.get('skipped',0)}，"
                         f"失败 {res.get('failed',0)}")
            if res.get("inserted") or res.get("updated") or res.get("status_changes"): need_refresh=True
        summary="；".join(parts) or "本轮无同步结果"
        self._set_sync_summary(summary); self.statusBar().showMessage(summary)
        if need_refresh: self.refresh()
        if getattr(self,"stack",None) is not None and self.stack.currentWidget() is self.sync_page:
            self.sync_page.refresh_status()
        if self._manual_sync_pending:
            self._manual_sync_pending=False
            QMessageBox.information(self,"同步结果（分平台）",
                "本轮按平台分别同步：一个平台故障不影响另一个平台；真实平台仅读取数据，不发送、不回写。\n"
                +"（未配置数据源的平台本轮未同步）\n"+"\n".join(lines))

    # ---- TP-API-001-R1：平台只读查询（连接探测/群列表/职位消息）----
    def submit_platform_query(self,fn,handler)->bool:
        """GUI 线程入口：登记后台只读查询并指定结果处理器。

        同一时间只允许一个查询（busy/pending 时拒绝并提示），
        handler(result_dict) 在 GUI 线程经队列信号回调。绝不发起写入请求。"""
        if self._platform_query_pending or self.platform_worker._busy:
            QMessageBox.information(self,"查询进行中","已有平台查询正在进行，请稍后再试（同一时间不重复发起）。")
            return False
        self._platform_query_handler=handler
        if not self.platform_worker.submit(fn):
            self._platform_query_handler=None
            QMessageBox.information(self,"查询进行中","已有平台查询正在进行，请稍后再试（同一时间不重复发起）。")
            return False
        self._platform_query_pending=True
        self.trigger_platform_query.emit()
        return True
    def _on_platform_query_done(self,result):
        """队列回调（GUI 线程）：把结果交给登记的处理器；无处理器时仅提示状态。"""
        self._platform_query_pending=False
        handler=self._platform_query_handler; self._platform_query_handler=None
        if handler is not None:
            try: handler(result)
            except Exception as exc: report_error(self,"平台查询结果处理失败",exc)
        else:
            self.statusBar().showMessage("平台查询已完成")
        self._update_status_labels()
    def _on_platform_query_error(self,message):
        self._platform_query_pending=False
        handler=self._platform_query_handler; self._platform_query_handler=None
        self.statusBar().showMessage(f"平台查询失败：{message}")
        if handler is not None:
            try: handler({"ok":False,"message":message,"errors":[{"kind":"exception","message":message}]})
            except Exception as exc: report_error(self,"平台查询结果处理失败",exc)
        else:
            QMessageBox.warning(self,"平台查询失败",message)
    def _on_platform_query_skipped(self):
        self._platform_query_pending=False
        self._platform_query_handler=None

    # ---- 界面操作 ----
    def _set_sync_btn_enabled(self,enabled):
        """TP-UI-002：手动同步按钮防重复点击（同步期间禁用，结束/异常回调恢复）。
        TP-UI-003：工作台底部控制栏「立即同步」按钮同一口径联动。"""
        page=getattr(self,"sync_page",None)
        btn=getattr(page,"sync_btn",None) if page is not None else None
        if btn is not None: btn.setEnabled(enabled)
        dash=getattr(self,"dashboard_page",None)
        dbtn=getattr(dash,"sync_btn",None) if dash is not None else None
        if dbtn is not None: dbtn.setEnabled(enabled)
    def manual_sync(self):
        self._manual_sync_pending=True
        self._set_sync_summary("手动同步进行中…")
        self._set_sync_btn_enabled(False)
        self.trigger_sync.emit()
    def open_node_config(self):
        NodeConfigDialog(self,self.node_service).exec()
        # 节点可能被配置/修改/确认：刷新状态提示与任务列表（不匹配任务已被服务层清扫）
        self._update_node_status(); self.refresh()
    def open_review(self):
        """0.1.5：待核验任务管理入口（needs_review 人工核验闭环）。"""
        ReviewDialog(self,self.repo).exec()
        self.refresh()  # 核验可能改变任务状态（重新入队/确认成功）
    def open_logs(self):
        SendLogDialog(self,self.repo,self.selected_id()).exec()
    def open_settings(self):
        dlg=SettingsDialog(self,self.settings)
        if dlg.exec():
            interval=dlg.apply()
            self.sync_timer.setInterval(interval*1000)
            self._update_status_labels()
            self.statusBar().showMessage(f"设置已保存：同步间隔 {interval} 秒")
    def open_api_config(self):
        """0.1.6：外部平台配置入口（保存后同步开关/间隔立即生效）。"""
        ApiConfigDialog(self,self.api_config,self.settings).exec()
        self.apply_sync_settings()
    def open_task_group(self):
        """0.1.6：API 任务群配置入口。"""
        TaskGroupDialog(self,self.task_group).exec()

    # ---- TP-UI-STD-002：底部固定操作栏 ----
    def _build_bottom_bar(self, parent_layout):
        """全局底部操作栏（所有页面可见）：节点状态 + 4 主按钮。

        按钮调用 MainWindow 已有的业务方法，不绕过服务层。
        任务执行按钮（暂停/恢复/停止）仅在选中 running 任务时启用。"""
        bar = QWidget()
        bar.setObjectName("BottomBar")
        bar.setFixedHeight(48)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(18, 6, 18, 6)
        bl.setSpacing(10)
        # 左侧：节点与运行状态
        self._bb_status = QLabel()
        self._bb_status.setObjectName("BottomBarStatus")
        bl.addWidget(self._bb_status, 1)
        # 右侧按钮
        self._bb_pause = QPushButton("暂停任务"); self._bb_pause.setProperty("btnKind", "secondary")
        self._bb_pause.setEnabled(False); self._bb_pause.clicked.connect(lambda: self._bb_task_action("pause"))
        self._bb_resume = QPushButton("恢复任务"); self._bb_resume.setProperty("btnKind", "secondary")
        self._bb_resume.setEnabled(False); self._bb_resume.clicked.connect(lambda: self._bb_task_action("resume"))
        self._bb_stop = QPushButton("停止任务"); self._bb_stop.setProperty("btnKind", "danger")
        self._bb_stop.setEnabled(False); self._bb_stop.clicked.connect(lambda: self._bb_task_action("stop"))
        self._bb_sync = QPushButton("立即同步"); self._bb_sync.setProperty("btnKind", "success")
        self._bb_sync.clicked.connect(self.manual_sync)
        for b in (self._bb_pause, self._bb_resume, self._bb_stop, self._bb_sync):
            b.setCursor(Qt.PointingHandCursor)
            bl.addWidget(b)
        self._bottom_bar = bar
        # 用户要求（2026-12-25）：隐藏底部节点状态与任务控制栏，减少页面拥挤
        bar.setVisible(False)
        parent_layout.addWidget(bar)
        self._refresh_bottom_bar()

    def _refresh_bottom_bar(self):
        """刷新底部栏节点/状态文字（由 _update_node_status 与 refresh 调用）。"""
        bar = getattr(self, "_bb_status", None)
        if bar is None: return
        node = self.node_service.get_node()
        wxid = node.get("wxid") or ""
        state = node.get("state", "unconfigured")
        try:
            real = bool(self.settings.get_real_send())
        except Exception:  # noqa: BLE001 —— 读取异常按模拟（fail closed）
            real = False
        mode_text = "真实发送" if real else "模拟模式"
        if state == "configured" and wxid:
            bar.setText(f"当前节点：{wxid}  |  运行状态：正常（{mode_text}）")
        elif state == "pending_confirm":
            bar.setText("当前节点：待确认  |  任务执行已暂停")
        else:
            bar.setText("当前节点：未配置  |  请先配置本机唯一节点 wxid")

    def _bb_task_action(self, action: str):
        """底部栏任务操作：调用 MainWindow 现有业务方法。"""
        tid = self.selected_id()
        if tid is None:
            QMessageBox.information(self, "请先选择任务", "请先在任务列表中选中一条任务。")
            return
        row = self.repo.get(tid)
        if row is None:
            QMessageBox.warning(self, "任务不存在", "该任务不存在或已被删除。"); self.refresh(); return
        if action == "pause":
            if row["status"] in ("pending", "sending"):
                try:
                    self.service.update_status(tid, "paused")
                    self.refresh()
                    self.statusBar().showMessage(f"任务 {tid} 已暂停")
                except Exception as e: QMessageBox.warning(self, "操作失败", str(e))
            else:
                QMessageBox.information(self, "无法暂停", f"任务当前状态「{status_label(row['status'])}」不支持暂停。")
        elif action == "resume":
            if row["status"] == "paused":
                try:
                    self.service.update_status(tid, "pending")
                    self.refresh()
                    self.statusBar().showMessage(f"任务 {tid} 已恢复待发送")
                except Exception as e: QMessageBox.warning(self, "操作失败", str(e))
            else:
                QMessageBox.information(self, "无法恢复", f"任务当前状态「{status_label(row['status'])}」不支持恢复。")
        elif action == "stop":
            if row["status"] in ("pending", "paused", "sending"):
                if QMessageBox.question(self, "确认停止",
                    f"确定停止任务 {tid} 吗？\n正在发送的任务将等待当前执行安全完成。",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
                    try:
                        self.service.update_status(tid, "stopped")
                        self.refresh()
                        self.statusBar().showMessage(f"任务 {tid} 已停止")
                    except Exception as e: QMessageBox.warning(self, "操作失败", str(e))
            else:
                QMessageBox.information(self, "无法停止", f"任务当前状态「{status_label(row['status'])}」不支持停止。")

    # ---- TP-UI-001：页面切换 / 同步设置 / 窗口行为 / 托盘 ----
    def switch_page(self,key):
        """导航切换：只切换堆栈页并刷新该页，不新建线程、不新建数据库连接。"""
        page=self.pages.get(key)
        if page is None: return
        self.stack.setCurrentWidget(page)
        self.sidebar.set_current(key)
        page.refresh()
    def _build_sync_adapter(self,platform=PLATFORM_HNWB):
        """TP-API-001 / R1 / R2：按平台 API 配置构建同步数据源（用户要求1/5/8）。

        hnwb：
        - 真实模式且地址+Key 齐备 → RealApiAdapter（hnwb.net 只读 GET，接入
          人工群映射与详情链路）；
        - 模拟模式且地址+Key 齐备 → HttpMockApiAdapter（真实 HTTP 访问独立
          模拟平台服务）；
        - 否则回退内置 MockTaskAdapter（示例数据）。
        sxjob：
        - 地址+Key 齐备 → SxjobApiAdapter（sxjob.net 仅 /job/list 只读）；
        - 未配置 → None（该平台本轮跳过，绝不回落模拟数据冒充真实平台）。
        所有适配器输出统一 ExternalTask 标准对象，UI/调度器不感知差异。"""
        config=self.api_configs[platform].get_config()
        if platform==PLATFORM_SXJOB:
            if config.get("base_url") and config.get("api_key"):
                return SxjobApiAdapter(config["base_url"],config["api_key"],
                                       repo=self.repo,node_service=self.node_service)
            return None
        mode=config.get("api_mode","mock")
        if config.get("base_url") and config.get("api_key"):
            if mode=="real":
                return RealApiAdapter(config["base_url"],config["api_key"],
                                      repo=self.repo,group_mapping=self.group_mappings[PLATFORM_HNWB])
            return HttpMockApiAdapter(config["base_url"],config["api_key"])
        return MockTaskAdapter()
    def _sync_adapter_signature(self,platform=PLATFORM_HNWB):
        config=self.api_configs[platform].get_config()
        return (config.get("api_mode","mock"),config.get("base_url",""),config.get("api_key",""))
    def apply_sync_settings(self):
        """按当前配置应用同步间隔与自动同步启停（同步页保存/外部平台配置共用）。
        TP-API-001：配置变化时重建同步适配器（SyncWorker 持 sync 引用，替换属性即可）。
        R2：两平台签名分别检查、分别重建；sxjob 已配置且开启自动同步时同样驱动定时器
        （同一 worker 线程串行执行，未配置平台自动跳过）。"""
        config=self.api_config.get_config()
        signature=self._sync_adapter_signature()
        if signature!=getattr(self,"_sync_adapter_sig",None):
            self.sync.adapter=self._build_sync_adapter()
            self._sync_adapter_sig=signature
        sx_sig=self._sync_adapter_signature(PLATFORM_SXJOB)
        if sx_sig!=self._sync_adapter_sigs.get(PLATFORM_SXJOB):
            self.sync_services[PLATFORM_SXJOB].adapter=self._build_sync_adapter(PLATFORM_SXJOB)
            self._sync_adapter_sigs[PLATFORM_SXJOB]=sx_sig
        self.sync_timer.setInterval(self.settings.get_sync_interval()*1000)
        sx_config=self.api_configs[PLATFORM_SXJOB].get_config()
        sx_active=(sx_config.get("auto_sync_enabled",False)
                   and self.sync_services[PLATFORM_SXJOB].adapter is not None)
        if config.get("auto_sync_enabled",True) or sx_active:
            if not self.sync_timer.isActive(): self.sync_timer.start()
        else:
            self.sync_timer.stop()
        self._update_auto_sync_button(); self._update_status_labels()
    def reload_ui_settings(self):
        """系统设置页保存窗口行为后重新加载（持久化于 app_settings.ui_settings）。"""
        self._ui_settings=load_ui_settings(self.repo)
    def show_task_detail(self,tid):
        """首页最近任务双击 → 任务详情（只读）。"""
        row=self.repo.get(tid)
        if row is None:
            QMessageBox.information(self,"无法查看","任务不存在或已被删除"); self.refresh(); return
        TaskDetailDialog(self,row).exec()
    @staticmethod
    def _app_icon():
        """应用图标：直接使用 taskpilot/assets/logo.png 原图，缺失时回退原蓝底 T。"""
        png = resource_path(os.path.join("assets", "logo_mark.png"))
        if os.path.exists(png):
            return QIcon(png)
        pm = QPixmap(32, 32); pm.fill(QColor(theme.PRIMARY))
        painter = QPainter(pm); painter.setPen(QColor("#FFFFFF"))
        font = painter.font(); font.setBold(True); font.setPixelSize(20); painter.setFont(font)
        painter.drawText(pm.rect(), Qt.AlignCenter, "T"); painter.end()
        return QIcon(pm)
    def _init_tray(self):
        """系统托盘：应用 logo 图标；双击恢复窗口；右键菜单显示/退出。"""
        self.tray=QSystemTrayIcon(self._app_icon(),self)
        self.tray.setToolTip(f"TaskPilot 开发测试版 {APP_VERSION}")
        menu=QMenu(self)
        menu.addAction("显示主窗口",self._restore_from_tray)
        menu.addSeparator()
        menu.addAction("退出",self._quit_from_tray)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()
    def _on_tray_activated(self,reason):
        if reason in (QSystemTrayIcon.DoubleClick,QSystemTrayIcon.Trigger):
            self._restore_from_tray()
    def _restore_from_tray(self):
        self.showNormal(); self.raise_(); self.activateWindow()
    def _quit_from_tray(self):
        self._force_quit=True; self.close()
    def minimize_to_tray(self):
        """顶部栏「最小化到托盘」：设置允许且托盘可用时隐藏窗口，否则普通最小化。"""
        if self._ui_settings.get("minimize_to_tray",True) and self.tray.isVisible():
            self.hide()
            self.tray.showMessage("TaskPilot","程序已最小化到系统托盘，后台调度与同步继续运行。双击托盘图标可恢复窗口。",
                                  QSystemTrayIcon.Information,3000)
        else:
            self.showMinimized()

    def toggle_auto_sync(self):
        """暂停/恢复自动同步（持久化到 API 配置；手动同步不受影响）。"""
        enabled=bool(self.api_config.get_config().get("auto_sync_enabled",True))
        self.api_config.set_auto_sync_enabled(not enabled)
        if not enabled:
            self.sync_timer.start()
            self.statusBar().showMessage(f"自动同步已恢复（{self._sync_source_text()}）")
        else:
            self.sync_timer.stop()
            self.statusBar().showMessage("自动同步已暂停（可点击「模拟同步」手动执行）")
        self._update_auto_sync_button(); self._update_status_labels()
    def _update_auto_sync_button(self):
        enabled=bool(self.api_config.get_config().get("auto_sync_enabled",True))
        self.auto_sync_button.setText("暂停自动同步" if enabled else "恢复自动同步")
    def refresh(self):
        """TP-UI-002-08：列表刷新统一异常处理（用户可读提示+技术日志），失败不崩溃。"""
        try:
            self._refresh_impl()
        except Exception as exc:
            report_error(self,"任务列表加载失败",exc)
    def _refresh_impl(self):
        rows=self.service.search(status=self.status_filter.currentData(),
                                 group_keyword=self.group_search.text(),
                                 wxid_keyword=self.wxid_search.text(),
                                 external_keyword=self.external_search.text())
        # TP-UI-001：时间筛选（界面层按计划时间字符串区间过滤，不改服务层查询）
        tp=getattr(self,"task_page",None)
        if tp is not None:
            tr=tp.time_range()
            if tr:
                lo,hi=tr
                rows=[r for r in rows if r["scheduled_at"] and lo<=r["scheduled_at"]<=hi]
        self.table.setRowCount(len(rows))
        keys=["id","wxid","group_name","message","scheduled_at","status","retry_count","source"]
        for i,row in enumerate(rows):
            for j,key in enumerate(keys):
                text=status_label(row[key]) if key=="status" else str(row[key] if row[key] is not None else "")
                self.table.setItem(i,j,QTableWidgetItem(text))
            # 0.1.6 追加列：显示名称（API编号_标题，不替代外部编号）/外部ID/同步时间/外部状态
            display=task_display_name(row.get("external_task_id"),row.get("title")) or "-"
            # R2 用户要求3：平台来源——sxjob 跨平台去重键带 "sxjob:" 前缀；
            # hnwb 沿用裸外部编号（旧记录零变化）；本地任务无外部编号。
            ext_id=str(row.get("external_task_id") or "")
            platform_src=("sxjob" if ext_id.startswith("sxjob:") else ("hnwb" if ext_id else "-"))
            extra=[display,row.get("external_task_id") or "-",row.get("synced_at") or "-",
                   row.get("external_status") or "-",platform_src]
            for j,text in enumerate(extra,start=len(keys)):
                self.table.setItem(i,j,QTableWidgetItem(str(text)))
        if tp is not None: tp.update_empty(len(rows))
        if getattr(self,"stack",None) is not None and self.stack.currentWidget() is self.dashboard_page:
            self.dashboard_page.refresh()
    def selected_id(self):
        r=self.table.currentRow()
        return int(self.table.item(r,0).text()) if r>=0 and self.table.item(r,0) else None
    def add_task(self):
        dlg=TaskDialog(self)
        if dlg.exec():
            try: self.service.add(dlg.task()); self.refresh()
            except Exception as e: QMessageBox.warning(self,"无法保存",str(e))
    def edit_task(self):
        tid=self.selected_id()
        if not tid: return
        row=self.repo.get(tid)
        if row is None:
            QMessageBox.warning(self,"无法编辑","任务不存在或已被删除"); self.refresh(); return
        # 0.1.3：sending（执行中）任务禁止编辑，界面明确提示
        if row["status"]=="sending":
            QMessageBox.information(self,"任务正在执行","该任务正在执行中（发送中），暂不能编辑；请等待执行完成后再试。"); return
        dlg=TaskDialog(self,row)
        if dlg.exec():
            # 保存前重读最新行：对话框打开期间任务可能被后台认领/完成，
            # 以数据库最新 status/source/external_task_id 回填，防止旧状态覆盖竞态
            latest=self.repo.get(tid)
            if latest is None:
                QMessageBox.warning(self,"无法保存","任务已被删除"); self.refresh(); return
            if latest["status"]=="sending":
                QMessageBox.information(self,"任务正在执行","该任务已开始执行（发送中），本次编辑未保存。"); self.refresh(); return
            task=dlg.task(); task.id=tid
            task.status=latest["status"]; task.source=latest["source"]; task.external_task_id=latest["external_task_id"]
            try: self.service.update(task); self.refresh()
            except Exception as e: QMessageBox.warning(self,"无法保存",str(e))
    def delete_task(self):
        tid=self.selected_id()
        if not tid: return
        row=self.repo.get(tid)
        if row is None:
            QMessageBox.warning(self,"无法删除","任务不存在或已被删除"); self.refresh(); return
        if row["status"]=="sending":
            QMessageBox.information(self,"任务正在执行","该任务正在执行中（发送中），暂不能删除；请等待执行完成后再试。"); return
        if QMessageBox.question(self,"确认删除","确定删除选中的任务吗？")==QMessageBox.Yes:
            try: self.service.delete(tid); self.refresh()
            except Exception as e: QMessageBox.warning(self,"无法删除",str(e)); self.refresh()

    # ---- 线程生命周期管理（0.1.3）----
    # 关闭流程：①停两个 QTimer 并断开触发信号（不再产生新同步/调度）；
    # ②runner.stop() 队列置 worker 停止标志 + quit + 限时 wait，正在执行的任务自然收尾；
    # ③超时 → event.ignore() 保持窗口存活（QThread 与其父窗口不被销毁），提示用户，
    #   由收尾定时器再次限时等待，最多重试 3 次；仍不结束则记录错误并保持窗口，
    #   绝不 terminate、绝不在线程运行时销毁 QThread。
    SHUTDOWN_WAIT_MS=2000
    SHUTDOWN_RETRY_LIMIT=3
    SHUTDOWN_RETRY_INTERVAL_MS=1000

    def _begin_shutdown(self):
        self._closing=True
        self.schedule_timer.stop(); self.sync_timer.stop()
        try:
            self.schedule_timer.timeout.disconnect(self.trigger_schedule.emit)
            self.sync_timer.timeout.disconnect(self.trigger_sync.emit)
        except (RuntimeError,TypeError):
            pass  # 已断开时忽略
        self.statusBar().showMessage("正在停止后台任务，请稍候…")

    def _try_shutdown(self)->bool:
        ok1=self.scheduler_runner.stop(wait_ms=self.SHUTDOWN_WAIT_MS)
        ok2=self.sync_runner.stop(wait_ms=self.SHUTDOWN_WAIT_MS)
        ok3=self.platform_runner.stop(wait_ms=self.SHUTDOWN_WAIT_MS)
        return ok1 and ok2 and ok3

    def _shutdown_retry(self):
        if self._try_shutdown():
            self._shutdown_timer.stop()
            self.close()  # 再次触发 closeEvent，此时线程已结束，正常放行
            return
        self._shutdown_retries+=1
        if self._shutdown_retries>=self.SHUTDOWN_RETRY_LIMIT:
            self._shutdown_timer.stop()
            self.statusBar().showMessage("后台任务仍未结束：窗口保持打开以保护执行中的任务，稍后可再次尝试关闭")
            QMessageBox.warning(self,"后台任务未结束",
                "后台任务在多次等待后仍未结束。为保护执行中的任务与数据库一致性，窗口保持打开（不会强制终止线程）。\n"
                "请稍后再次尝试关闭；若长时间无响应，请通过日志排查后台任务。")

    def closeEvent(self,event):
        """退出处理：托盘/询问分支（TP-UI-001）→ 原安全关闭流程。
        默认 close_action=exit：先停定时器与触发信号，再限时等待后台线程收尾；
        超时保持窗口重试，不 terminate。"""
        if not getattr(self,"_closing",False) and not getattr(self,"_force_quit",False):
            action=self._ui_settings.get("close_action","exit")
            tray_ok=getattr(self,"tray",None) is not None and self.tray.isVisible()
            if action=="tray" and tray_ok:
                event.ignore(); self.hide()
                self.tray.showMessage("TaskPilot","程序已最小化到系统托盘，后台任务继续运行。双击图标恢复窗口，右键菜单可退出。",
                                      QSystemTrayIcon.Information,3000)
                return
            if action=="ask" and tray_ok:
                box=QMessageBox(QMessageBox.Question,"关闭 TaskPilot",
                    "请选择关闭方式：\n退出程序——等待后台任务安全收尾后退出；\n最小化到托盘——窗口隐藏，后台调度与同步继续运行。",
                    QMessageBox.NoButton,self)
                b_exit=box.addButton("退出程序",QMessageBox.YesRole)
                b_tray=box.addButton("最小化到托盘",QMessageBox.NoRole)
                box.addButton("取消",QMessageBox.RejectRole)
                box.exec()
                clicked=box.clickedButton()
                if clicked is b_tray:
                    event.ignore(); self.hide()
                    self.tray.showMessage("TaskPilot","程序已最小化到系统托盘。",QSystemTrayIcon.Information,3000)
                    return
                if clicked is not b_exit:
                    event.ignore(); return
        if not getattr(self,"_closing",False):
            self._begin_shutdown()
            self._shutdown_retries=0
            self._shutdown_timer=QTimer(self)
            self._shutdown_timer.setInterval(self.SHUTDOWN_RETRY_INTERVAL_MS)
            self._shutdown_timer.timeout.connect(self._shutdown_retry)
        if self._try_shutdown():
            if hasattr(self,"_shutdown_timer"): self._shutdown_timer.stop()
            if getattr(self,"tray",None) is not None: self.tray.hide()
            super().closeEvent(event)
            return
        # 超时保护：忽略关闭事件，窗口与 QThread 均保持存活，定时重试收尾
        event.ignore()
        self.statusBar().showMessage("后台任务尚未结束，正在等待收尾（窗口暂不关闭）…")
        if not self._shutdown_timer.isActive() and self._shutdown_retries<self.SHUTDOWN_RETRY_LIMIT:
            self._shutdown_timer.start()
