"""统一日志初始化（0.1.1 新增）。

约定：日志写入数据目录下 logs/taskpilot.log（滚动，单文件 1MB，保留 3 份）。
只记录任务 ID、状态、错误类别等诊断信息；不得记录消息正文、令牌、激活码等敏感内容。
"""
import logging
from logging.handlers import RotatingFileHandler
from .config import DATA_DIR

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

def setup_logging(level: int = logging.INFO) -> None:
    log_dir = DATA_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / "taskpilot.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root = logging.getLogger()
    root.setLevel(level)
    # 幂等：避免重复初始化叠加 handler
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        root.addHandler(handler)