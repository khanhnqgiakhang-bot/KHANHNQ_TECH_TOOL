"""
khanh_tool.core.logger
Setup logging tap trung - RotatingFileHandler 2MB x3.
Dung: from khanh_tool.core.logger import get_logger, log_event
"""
from __future__ import annotations

import logging
from pathlib import Path

_LOG_DIR  = Path(__file__).parent.parent.parent  # thu muc goc chua khanh_tool/
_LOG_FILE = _LOG_DIR / "system_repair.log"

def _build_logger() -> logging.Logger:
    logger = logging.getLogger("KhanhTool")
    if logger.handlers:          # da init roi - tranh double handler
        return logger
    logger.setLevel(logging.DEBUG)
    # Console handler (WARNING+)
    ch = logging.StreamHandler()
    ch.setLevel(logging.WARNING)
    ch.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S"))
    logger.addHandler(ch)
    # File handler (DEBUG+, rotate 2MB x3)
    try:
        from logging.handlers import RotatingFileHandler
        fh = RotatingFileHandler(
            _LOG_FILE, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)-8s] %(message)s", "%Y-%m-%d %H:%M:%S"
        ))
        logger.addHandler(fh)
    except Exception:
        pass  # thu muc read-only - bo qua
    return logger


logger = _build_logger()


def get_logger() -> logging.Logger:
    return logger


def log_event(msg: str, level: str = "INFO") -> None:
    """
    Shortcut ghi log tu bat ky dau trong tool.
    level: DEBUG | INFO | WARNING | ERROR
    """
    lv = getattr(logging, level.upper(), logging.INFO)
    logger.log(lv, msg)
