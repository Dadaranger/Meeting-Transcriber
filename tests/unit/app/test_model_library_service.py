from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from threading import Event

import pytest

from meeting_transcriber.app.model_library_service import (
    ModelDownloadState,
    ModelLibraryError,
    ModelLibraryService,
)
from meeting_transcriber.processing.model_download import (
    ModelDownloadCancelled,
    ModelDownloadError,
)
from meeting_transcriber.processing.model_library import ModelAvailability


class FakeDownloader:
    def __init__(self, *, error: Exception | None = None, wait_for_cancel: bool = False):
        self.error = error
        self.wait_for_cancel = wait_for_cancel
        self.started = Event()
        self.calls: list[str] = []

    def ensure_available(
        self,
        model_name: str,
        *,
        cancel_requested: Callable[[], bool],
        progress_callback: Callable[[int, int], None],
    ) -> object:
        self.calls.append(model_name)
        progress_callback(10, 100)
        self.started.set()
        if self.wait_for_cancel:
            while not cancel_requested():
                Event().wait(0.01)
            raise ModelDownloadCancelled("cancelled")
        if self.error is not None:
            raise self.error
        progress_callback(100, 100)
        return None


def test_statuses_list_each_profile_model_once(tmp_path: Path) -> None:
    bundled = tmp_path / "bundled"
    (bundled / "small").mkdir(parents=True)
    for name in ("config.json", "model.bin", "tokenizer.json"):
        (bundled / "small" / name).write_bytes(b"x")
    service = ModelLibraryService(tmp_path / "cache", bundled, downloader=FakeDownloader())

    statuses = service.statuses()

    assert [status.model_name for status in statuses] == ["small", "medium", "large-v3"]
    assert statuses[0].availability is ModelAvailability.INCLUDED
    assert statuses[1].availability is ModelAvailability.NOT_DOWNLOADED


def test_download_reports_progress_and_completion(tmp_path: Path) -> None:
    downloader = FakeDownloader()
    service = ModelLibraryService(tmp_path, downloader=downloader)

    service.start_download("medium")
    progress = service.wait()

    assert downloader.calls == ["medium"]
    assert progress.state is ModelDownloadState.COMPLETED
    assert (progress.downloaded_bytes, progress.total_bytes) == (100, 100)
    assert not service.is_downloading


def test_download_failure_keeps_the_actionable_message(tmp_path: Path) -> None:
    service = ModelLibraryService(
        tmp_path,
        downloader=FakeDownloader(error=ModelDownloadError("Check the internet connection")),
    )

    service.start_download("medium")
    progress = service.wait()

    assert progress.state is ModelDownloadState.FAILED
    assert progress.error == "Check the internet connection"


def test_unexpected_failure_is_reported_instead_of_hanging(tmp_path: Path) -> None:
    service = ModelLibraryService(tmp_path, downloader=FakeDownloader(error=OSError("boom")))

    service.start_download("medium")
    progress = service.wait()

    assert progress.state is ModelDownloadState.FAILED
    assert progress.error is not None and "medium" in progress.error


def test_only_one_download_runs_and_it_can_be_cancelled(tmp_path: Path) -> None:
    downloader = FakeDownloader(wait_for_cancel=True)
    service = ModelLibraryService(tmp_path, downloader=downloader)

    service.start_download("large-v3")
    assert downloader.started.wait(5)
    assert service.is_downloading
    with pytest.raises(ModelLibraryError):
        service.start_download("medium")
    service.cancel()
    progress = service.wait()

    assert progress.state is ModelDownloadState.CANCELLED
    assert downloader.calls == ["large-v3"]
