import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


class _ZoneFilter(logging.Filter):
    """Chạy đa luồng: gắn tên vùng ([V1], [V2]...) vào từng dòng log."""

    def filter(self, record):
        name = record.threadName or ""
        record.zone = f"[{name}] " if name.startswith("V") else ""
        return True


def get_logger(name: str = "vatbot", log_file: str = "vatbot.log") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(zone)s%(message)s",
        datefmt="%H:%M:%S",
    )
    logger.addFilter(_ZoneFilter())
    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    fh = RotatingFileHandler(log_path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    # PyInstaller --windowed: sys.stdout có thể là None → skip stream handler
    if sys.stdout is not None:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
        try:
            sh = logging.StreamHandler(sys.stdout)
            sh.setFormatter(fmt)
            logger.addHandler(sh)
        except Exception:
            pass
    return logger
