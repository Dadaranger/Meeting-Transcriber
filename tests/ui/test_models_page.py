from __future__ import annotations

from pathlib import Path

from pytestqt.qtbot import QtBot

from meeting_transcriber.app.model_library_service import (
    ModelDownloadProgress,
    ModelDownloadState,
)
from meeting_transcriber.domain.transcript import TranscriptionProfile
from meeting_transcriber.processing.model_library import ModelAvailability, ModelStatus
from meeting_transcriber.ui.models_page import ModelsPage
from meeting_transcriber.ui.transcription_page import TranscriptionPage


class FakeLibrary:
    def __init__(self) -> None:
        self.availability = {
            "small": ModelAvailability.INCLUDED,
            "medium": ModelAvailability.NOT_DOWNLOADED,
            "large-v3": ModelAvailability.NOT_DOWNLOADED,
        }
        self.current = ModelDownloadProgress()
        self.started: list[str] = []
        self.cancelled = False

    @property
    def is_downloading(self) -> bool:
        return self.current.active

    def statuses(self) -> list[ModelStatus]:
        return [
            ModelStatus(name, value, 500 * 1024 * 1024) for name, value in self.availability.items()
        ]

    def start_download(self, model_name: str) -> None:
        self.started.append(model_name)
        self.current = ModelDownloadProgress(ModelDownloadState.CONTACTING, model_name)

    def cancel(self) -> None:
        self.cancelled = True

    def progress(self) -> ModelDownloadProgress:
        return self.current


def test_models_page_shows_readiness_and_runs_a_visible_download(qtbot: QtBot) -> None:
    library = FakeLibrary()
    page = ModelsPage(library)
    qtbot.addWidget(page)
    page.show()
    activity: list[bool] = []
    page.download_activity_changed.connect(activity.append)

    assert page.cards["small"].status_label.text() == "Ready: included with the app"
    assert page.cards["small"].download_button.isHidden()
    assert "Not downloaded" in page.cards["medium"].status_label.text()

    page.cards["medium"].download_button.click()

    assert library.started == ["medium"]
    assert activity == [True]
    assert page.progress_card.isVisible()
    assert page.progress_bar.maximum() == 0
    assert "huggingface.co" in page.progress_detail.text()
    assert not page.cards["large-v3"].download_button.isEnabled()

    library.current = ModelDownloadProgress(
        ModelDownloadState.DOWNLOADING, "medium", 256 * 1024 * 1024, 1024 * 1024 * 1024
    )
    page.refresh()
    assert page.progress_bar.value() == 25
    assert "256 MB of 1.0 GB" in page.progress_detail.text()

    page.cancel_button.click()
    assert library.cancelled

    library.availability["medium"] = ModelAvailability.DOWNLOADED
    library.current = ModelDownloadProgress(ModelDownloadState.COMPLETED, "medium")
    page.refresh()
    assert activity == [True, False]
    assert page.progress_card.isHidden()
    assert page.cards["medium"].status_label.text() == "Ready: downloaded"
    assert page.message_label.text() == "The Balanced model is ready to use."
    assert not page.poll_timer.isActive()


def test_models_page_shows_a_failed_download_reason(qtbot: QtBot) -> None:
    library = FakeLibrary()
    page = ModelsPage(library)
    qtbot.addWidget(page)
    page.show()
    library.current = ModelDownloadProgress(
        ModelDownloadState.FAILED, "medium", error="Check the internet connection and retry"
    )

    page.refresh()

    assert page.message_label.isVisible()
    assert page.message_label.text() == "Check the internet connection and retry"
    assert page.cards["medium"].download_button.isEnabled()


def test_transcription_page_defaults_to_a_model_that_is_ready(qtbot: QtBot, tmp_path: Path) -> None:
    page = TranscriptionPage()
    qtbot.addWidget(page)
    assert page.profile_combo.currentData() == TranscriptionProfile.BALANCED.value

    page.set_model_statuses(FakeLibrary().statuses())

    assert page.profile_combo.currentData() == TranscriptionProfile.FAST.value
    assert page.profile_description.text().startswith("Ready: this model is included")
    page.profile_combo.setCurrentIndex(2)
    assert page.profile_description.text().startswith("Not downloaded yet")
