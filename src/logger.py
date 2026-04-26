"""logger.py — Centralized colored logger."""

import logging
import sys

_FMT  = "%(asctime)s  %(levelname)-8s  %(name)s — %(message)s"
_DATE = "%H:%M:%S"

_COLORS = {
    "DEBUG":    "\033[36m",
    "INFO":     "\033[32m",
    "WARNING":  "\033[33m",
    "ERROR":    "\033[31m",
    "CRITICAL": "\033[35m",
}
_RESET = "\033[0m"


class _ColorFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        color = _COLORS.get(record.levelname, "")
        record.levelname = f"{color}{record.levelname}{_RESET}"
        return super().format(record)


_handler = logging.StreamHandler(sys.stdout)
_handler.setFormatter(_ColorFormatter(_FMT, datefmt=_DATE))

logging.basicConfig(level=logging.INFO, handlers=[_handler])


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
