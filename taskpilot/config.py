from pathlib import Path
import os
import sys

APP_NAME = "TaskPilot"
APP_VERSION = "0.2.1"  # 0.2.1 候选版（TP-ROADMAP 后续阶段：GROUP/LIC/SEC/SET/API-002/CALLBACK/NOTIFY/OPS）
DATA_DIR = Path(os.environ.get("TASKPILOT_DATA_DIR", Path.home() / ".taskpilot"))
DB_PATH = DATA_DIR / "taskpilot.db"
SYNC_INTERVAL_SECONDS = 30


def resource_path(rel: str) -> str:
    """包内资源绝对路径（兼容源码运行与 PyInstaller onefile/onedir 打包）。"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        p = Path(base) / "taskpilot" / rel
        if p.exists():
            return str(p)
    return str(Path(__file__).resolve().parent / rel)
