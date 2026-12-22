from pathlib import Path
import os

APP_NAME = "TaskPilot"
APP_VERSION = "0.1.9-INT1"  # TP-INT-001 集成候选版（UI-003 0.1.9 ＋ API R3）
DATA_DIR = Path(os.environ.get("TASKPILOT_DATA_DIR", Path.home() / ".taskpilot"))
DB_PATH = DATA_DIR / "taskpilot.db"
SYNC_INTERVAL_SECONDS = 30
