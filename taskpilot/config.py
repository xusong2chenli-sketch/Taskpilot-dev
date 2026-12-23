from pathlib import Path
import os

APP_NAME = "TaskPilot"
APP_VERSION = "0.2.0"  # TP-UI-STD-002 视觉重构正式版
DATA_DIR = Path(os.environ.get("TASKPILOT_DATA_DIR", Path.home() / ".taskpilot"))
DB_PATH = DATA_DIR / "taskpilot.db"
SYNC_INTERVAL_SECONDS = 30
