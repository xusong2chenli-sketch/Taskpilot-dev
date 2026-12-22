"""统一提示/空数据/加载状态组件（TP-UI-001 §6：所有页面统一使用）。

0.1.7 TP-UI-002-08：新增 report_error 统一异常反馈——用户看得懂的提示 +
技术日志保留排查信息；API Key/密码/令牌等敏感内容不写入用户提示。
"""
import logging

from PySide6.QtWidgets import QLabel, QMessageBox
from PySide6.QtCore import Qt

logger = logging.getLogger(__name__)


def hint(text: str, kind: str = "info") -> QLabel:
    """页面级提示条：info 蓝底 / warn 橙底 / error 红底。"""
    label = QLabel(text)
    label.setObjectName({"info": "HintInfo", "warn": "HintWarn", "error": "HintError"}.get(kind, "HintInfo"))
    label.setWordWrap(True)
    return label


def empty_label(text: str = "暂无数据") -> QLabel:
    label = QLabel(text)
    label.setObjectName("EmptyState")
    label.setAlignment(Qt.AlignCenter)
    return label


def loading_label(text: str = "加载中…") -> QLabel:
    label = QLabel(text)
    label.setObjectName("LoadingState")
    return label


def sync_table_empty(table, empty: QLabel, row_count: int) -> None:
    """统一空数据切换：有数据显表格，无数据显空态提示。"""
    table.setVisible(row_count > 0)
    empty.setVisible(row_count == 0)


def report_error(parent, title: str, exc: Exception, user_message: str = None) -> None:
    """统一异常反馈（TP-UI-002-08）。

    - 技术日志：logger.exception 记录完整堆栈，供排查（日志不含 API Key 等
      凭据值；业务异常消息本身由服务层保证不含敏感内容）。
    - 用户提示：业务校验异常（ValueError）直接展示服务层可读消息；其他异常
      （数据库/服务故障）展示通用文案+异常类型，避免把底层细节或参数值抛给
      用户界面。数据库连接异常、加载/保存失败、服务调用异常均走此入口，
      保证 UI 不崩溃。
    """
    logger.exception("%s：%s", title, exc)
    if user_message:
        text = user_message
    elif isinstance(exc, ValueError):
        text = str(exc) or "输入或配置不符合要求"
    else:
        text = (f"操作失败（{type(exc).__name__}）。请检查数据库文件是否可读写、"
                f"配置是否正确；详细技术信息已写入日志。")
    QMessageBox.warning(parent, title, text)