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
    try:
        db=Database(); repo=TaskRepository(db)
    except SchemaVersionError as e:
        QMessageBox.critical(None, "数据库版本不受支持", str(e))
        return 3
    # 0.1.2：启动时写入默认配置（重试上限默认 3、同步间隔默认 30 秒；仅缺失时写，不覆盖用户设置）
    SettingsService(repo).ensure_app_defaults()
    window=MainWindow(repo); window.show()
    return app.exec()
