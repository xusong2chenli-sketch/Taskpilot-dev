def main():
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        print("未安装 PySide6。请先运行：python -m pip install -r requirements.txt")
        return 2
    from .logutil import setup_logging
    from .database import Database
    from .migrations import SchemaVersionError
    from .repository import TaskRepository
    from .services.settings_service import SettingsService
    from .ui.main_window import MainWindow
    setup_logging()
    app=QApplication([])
    # TP-OPS-001：未捕获异常兜底——写日志（已脱敏）并提示，不静默崩溃
    def _excepthook(exc_type, exc, tb):
        import logging, traceback
        from .security_utils import sanitize_text
        logging.getLogger("taskpilot.crash").error(
            "未捕获异常：%s", "".join(traceback.format_exception(exc_type, exc, tb))[:4000])
        try:
            QMessageBox.critical(None, "程序异常",
                "发生未预期的错误，详情已写入运行日志（已脱敏）。\n"
                f"{sanitize_text(str(exc))[:300]}")
        except Exception:
            pass
    sys_excepthook = _excepthook
    import sys as _sys
    _sys.excepthook = sys_excepthook
    try:
        db=Database(); repo=TaskRepository(db)
    except SchemaVersionError as e:
        QMessageBox.critical(None, "数据库版本不受支持", str(e))
        return 3
    # 0.1.2：启动时写入默认配置（重试上限默认 3、同步间隔默认 30 秒；仅缺失时写，不覆盖用户设置）
    SettingsService(repo).ensure_app_defaults()
    # TP-SET-001：应用持久化的日志级别（默认 INFO；用户改级别重启后生效）
    from .services.config_service import ConfigService
    ConfigService(repo).apply_log_level()
    # TP-OPS-001：启动自检（完整性/磁盘/目录可写），告警只提示不阻断
    try:
        from .services.ops_service import startup_self_check
        for w in startup_self_check(db_path=db.path):
            import logging
            logging.getLogger("taskpilot.startup").warning("启动自检：%s", w)
    except Exception:
        pass
    window=MainWindow(repo); window.show()
    return app.exec()
