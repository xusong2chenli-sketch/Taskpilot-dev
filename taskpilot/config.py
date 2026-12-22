from pathlib import Path
import os

APP_NAME = "TaskPilot"
APP_VERSION = "0.1.8-R2"
DATA_DIR = Path(os.environ.get("TASKPILOT_DATA_DIR", Path.home() / ".taskpilot"))
DB_PATH = DATA_DIR / "taskpilot.db"
SYNC_INTERVAL_SECONDS = 30
