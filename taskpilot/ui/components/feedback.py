"""统一提示/空数据/加载状态组件（TP-UI-001 §6：所有页面统一使用）。"""
from PySide6.QtWidgets import QLabel
from PySide6.QtCore import Qt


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