"""Logging configuration for the application."""

from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path

LOG_FORMAT = (
    "%(levelname)s | %(asctime)s | module.%(module)s | func.%(funcName)s | %(message)s"
)
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M"
LOGS_DIR = Path("logs")


def _get_log_format() -> str:
    """Prefix log entries with a debug marker when DEBUG is enabled."""
    debug_enabled = os.getenv("DEBUG", "false").strip().lower() == "true"
    if debug_enabled:
        return f"[DEBUG MODE] {LOG_FORMAT}"
    return LOG_FORMAT


def file_handler_is_configured() -> bool:
    """Check whether the root logger already writes to a file."""

    root_logger = logging.getLogger()
    return any(
        isinstance(handler, logging.FileHandler) for handler in root_logger.handlers
    )


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Replace root handlers with a console stream at the requested log level."""

    logging.basicConfig(
        level=level,
        format=_get_log_format(),
        datefmt=LOG_DATE_FORMAT,
        handlers=[logging.StreamHandler()],
        force=True,
    )

    return logging.getLogger()


def from_now_filehandler(level: int = logging.INFO) -> logging.Logger:
    """Send subsequent logs to both the console and a timestamped UTF-8 file."""

    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_path = LOGS_DIR / f"log_novara_p2p_{timestamp}.log"
    stream_handler = logging.StreamHandler()
    file_handler = logging.FileHandler(file_path, encoding="utf-8")
    logging.basicConfig(
        level=level,
        format=_get_log_format(),
        datefmt=LOG_DATE_FORMAT,
        handlers=[stream_handler, file_handler],
        force=True,
    )

    return logging.getLogger()
