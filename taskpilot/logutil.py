"""统一日志初始化（0.1.1 新增；TP-SEC-001 日志安全加固）。

约定：
- 日志写入数据目录下 logs/taskpilot.log（滚动，单文件 1MB，保留 3 份）。
- TP-SEC-001：所有落盘日志在输出端强制脱敏——凭据键值（api_key/token/
  password/authorization 等）、裸手机号/邮箱/证件号/IP 一律打码。复用
  taskpilot.security_utils.sanitize_text（与 API 层同一套脱敏口径）；
  异常堆栈经 SecureFormatter 同样脱敏，防止服务端报文/密钥回显进日志。
- 脱敏是兜底防线："默认不传入敏感数据"仍是第一开发规约（不得把消息正文、
  令牌、激活码等写进日志调用参数）。
- 过滤器自身异常时丢弃该条记录（fail closed，不输出未脱敏内容）。
"""
import logging
from logging.handlers import RotatingFileHandler

from .config import DATA_DIR
from .security_utils import sanitize_text

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 3


class RedactingFilter(logging.Filter):
    """输出端强制脱敏：对完成 %(args) 插值后的最终消息打码。"""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            safe = sanitize_text(msg)
            if safe != msg:
                record.msg = safe
                record.args = ()
            return True
        except Exception:
            # fail closed：脱敏环节出错时宁可丢日志，不漏敏感原文
            return False


class SecureFormatter(logging.Formatter):
    """异常堆栈脱敏（stack 文本在 filter 之后由 formatter 生成，需单独覆盖）。"""

    def formatException(self, ei) -> str:
        try:
            return sanitize_text(super().formatException(ei))
        except Exception:
            return "[异常堆栈已省略：脱敏处理失败]"


def setup_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    root.setLevel(level)
    # 幂等：已有滚动 handler 时直接返回，不创建/泄漏多余文件句柄
    if any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        return
    log_dir = DATA_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / "taskpilot.log", maxBytes=MAX_BYTES,
                                  backupCount=BACKUP_COUNT, encoding="utf-8")
    handler.setFormatter(SecureFormatter(LOG_FORMAT))
    handler.addFilter(RedactingFilter())
    root.addHandler(handler)
