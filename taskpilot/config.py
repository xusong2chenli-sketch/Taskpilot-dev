from pathlib import Path
import os

APP_NAME = "TaskPilot"
APP_VERSION = "0.2.1"  # 0.2.1 候选版（TP-ROADMAP 后续阶段：GROUP/LIC/SEC/SET/API-002/CALLBACK/NOTIFY/OPS）
DATA_DIR = Path(os.environ.get("TASKPILOT_DATA_DIR", Path.home() / ".taskpilot"))
DB_PATH = DATA_DIR / "taskpilot.db"
SYNC_INTERVAL_SECONDS = 30
