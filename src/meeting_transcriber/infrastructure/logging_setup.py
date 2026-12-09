from __future__ import annotations

import logging
import re
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

LOG_FILE_NAME = "meeting-transcriber.log"
MAX_LOG_BYTES = 1_000_000
LOG_BACKUP_COUNT = 5
_HANDLER_MARKER = "_meeting_transcriber_file_handler"
_SECRET_PATTERNS = (
    re.compile(r"hf_[A-Za-z0-9]{8,}"),
    re.compile(r"(?i)(authorization:\s*bearer\s+)\S+"),
)


class RedactingFormatter(logging.Formatter):
    """Format records with access tokens removed, so logs are safe to share."""

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for pattern in _SECRET_PATTERNS:
            text = pattern.sub(
                lambda match: (match.group(1) if match.groups() else "hf_") + "***", text
            )
        return text


def configure_logging(directory: Path, *, level: int = logging.INFO) -> Path | None:
    """Write a rotating diagnostic log and record uncaught exceptions from any thread.

    Returns the log file path, or None when the log folder cannot be written. Logging
    never blocks the application from starting.
    """

    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_MARKER, False):
            root.removeHandler(handler)
            handler.close()

    log_path = directory / LOG_FILE_NAME
    try:
        directory.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=MAX_LOG_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
    except OSError:
        return None
    setattr(file_handler, _HANDLER_MARKER, True)
    file_handler.setFormatter(
        RedactingFormatter("%(asctime)s %(levelname)s [%(threadName)s] %(name)s: %(message)s")
    )
    root.addHandler(file_handler)
    logging.captureWarnings(True)
    _install_exception_hooks()
    return log_path


def _install_exception_hooks() -> None:
    previous_hook = sys.excepthook
    if getattr(previous_hook, _HANDLER_MARKER, False):
        return

    def log_uncaught(
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_traceback: TracebackType | None,
    ) -> None:
        if not issubclass(exc_type, KeyboardInterrupt):
            logging.getLogger("meeting_transcriber").critical(
                "Uncaught exception", exc_info=(exc_type, exc_value, exc_traceback)
            )
        previous_hook(exc_type, exc_value, exc_traceback)

    setattr(log_uncaught, _HANDLER_MARKER, True)
    sys.excepthook = log_uncaught

    previous_thread_hook = threading.excepthook

    def log_uncaught_thread(arguments: threading.ExceptHookArgs) -> None:
        if arguments.exc_value is not None:
            logging.getLogger("meeting_transcriber").critical(
                "Uncaught exception in thread %s",
                arguments.thread.name if arguments.thread else "unknown",
                exc_info=(arguments.exc_type, arguments.exc_value, arguments.exc_traceback),
            )
        previous_thread_hook(arguments)

    threading.excepthook = log_uncaught_thread
