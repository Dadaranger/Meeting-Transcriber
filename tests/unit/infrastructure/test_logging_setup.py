from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from meeting_transcriber.infrastructure.logging_setup import LOG_FILE_NAME, configure_logging


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level
    excepthook = sys.excepthook
    thread_hook = threading.excepthook
    yield
    for handler in list(root.handlers):
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level)
    sys.excepthook = excepthook
    threading.excepthook = thread_hook


def _flush() -> None:
    for handler in logging.getLogger().handlers:
        handler.flush()


def test_log_file_is_created_and_records_messages(tmp_path: Path) -> None:
    log_path = configure_logging(tmp_path / "logs")

    logging.getLogger("meeting_transcriber.test").warning("device %s lost", "USB mic")
    _flush()

    assert log_path == tmp_path / "logs" / LOG_FILE_NAME
    text = log_path.read_text(encoding="utf-8")
    assert "WARNING" in text
    assert "device USB mic lost" in text


def test_access_tokens_are_redacted(tmp_path: Path) -> None:
    log_path = configure_logging(tmp_path)
    assert log_path is not None

    logging.getLogger("meeting_transcriber.test").error(
        "download failed with hf_AbCdEf1234567890xyz and Authorization: Bearer secret123"
    )
    _flush()

    text = log_path.read_text(encoding="utf-8")
    assert "hf_AbCdEf1234567890xyz" not in text
    assert "secret123" not in text
    assert "hf_***" in text


def test_reconfiguring_does_not_duplicate_lines(tmp_path: Path) -> None:
    configure_logging(tmp_path)
    log_path = configure_logging(tmp_path)
    assert log_path is not None

    logging.getLogger("meeting_transcriber.test").warning("only once")
    _flush()

    assert log_path.read_text(encoding="utf-8").count("only once") == 1


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_uncaught_thread_exceptions_are_logged(tmp_path: Path) -> None:
    log_path = configure_logging(tmp_path)
    assert log_path is not None

    def explode() -> None:
        raise RuntimeError("worker exploded")

    worker = threading.Thread(target=explode, name="capture-test")
    worker.start()
    worker.join()
    _flush()

    text = log_path.read_text(encoding="utf-8")
    assert "Uncaught exception in thread capture-test" in text
    assert "worker exploded" in text


def test_unwritable_log_folder_does_not_block_startup(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("file", encoding="utf-8")

    assert configure_logging(blocker / "logs") is None
