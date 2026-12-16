from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from meeting_transcriber.app.model_library_service import (
    ModelDownloadProgress,
    ModelDownloadState,
    ModelLibrary,
    ModelLibraryError,
)
from meeting_transcriber.processing.model_library import ModelAvailability, ModelStatus
from meeting_transcriber.ui.scrolling import create_scrollable_page
from meeting_transcriber.ui.widgets import make_label as _label

MODEL_TITLES = {
    "small": "Fast",
    "medium": "Balanced",
    "large-v3": "Best accuracy",
}
MODEL_SUMMARIES = {
    "small": "Quickest results. Good for clear audio and for slower computers.",
    "medium": "Better accuracy for most meetings. Several times slower than Fast.",
    "large-v3": "Most accurate. Needs the most memory and can take longer than the meeting.",
}
_MEBIBYTE = 1024 * 1024


def _size_text(byte_count: int) -> str:
    if byte_count >= 1024 * _MEBIBYTE:
        return f"{byte_count / (1024 * _MEBIBYTE):.1f} GB"
    return f"{byte_count / _MEBIBYTE:.0f} MB"


class ModelCard(QFrame):
    download_requested = Signal(str)

    def __init__(self, status: ModelStatus, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("recordingCard")
        self.model_name = status.model_name
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(18)
        text = QVBoxLayout()
        text.setSpacing(4)
        title = MODEL_TITLES.get(status.model_name, status.model_name)
        text.addWidget(_label(title, "sectionTitle", wrap=True))
        text.addWidget(_label(MODEL_SUMMARIES.get(status.model_name, ""), "muted", wrap=True))
        self.status_label = _label("", "diagnosticValue", wrap=True)
        text.addWidget(self.status_label)
        layout.addLayout(text, 1)
        self.download_button = QPushButton("Download")
        self.download_button.setObjectName("primaryButton")
        self.download_button.setAccessibleName(f"Download the {title} speech model")
        self.download_button.clicked.connect(lambda: self.download_requested.emit(self.model_name))
        layout.addWidget(self.download_button)
        self.set_status(status, download_active=False)

    def set_status(self, status: ModelStatus, *, download_active: bool) -> None:
        size = _size_text(status.approximate_bytes)
        if status.availability is ModelAvailability.INCLUDED:
            self.status_label.setText("Ready: included with the app")
        elif status.availability is ModelAvailability.DOWNLOADED:
            self.status_label.setText("Ready: downloaded")
        else:
            self.status_label.setText(f"Not downloaded (about {size})")
        self.download_button.setVisible(not status.ready)
        self.download_button.setEnabled(not download_active)


class ModelsPage(QWidget):
    """Show which speech models are ready and download the others with visible progress."""

    download_activity_changed = Signal(bool)

    def __init__(self, library: ModelLibrary, parent: QWidget | None = None):
        super().__init__(parent)
        self.library = library
        self._was_active = False
        root, self.scroll_area = create_scrollable_page(
            self,
            accessible_name="Speech models",
            margins=(38, 32, 38, 32),
            spacing=16,
        )
        root.addWidget(_label("SPEECH MODELS", "eyebrow"))
        root.addWidget(_label("Get models before you need them", "pageTitle", wrap=True))
        root.addWidget(
            _label(
                "Transcription runs on this computer and needs a speech model. Download the "
                "ones you want here, once, while you have a good connection. Nothing from "
                "your meetings is sent anywhere.",
                "muted",
                wrap=True,
            )
        )

        self.progress_card = QFrame()
        self.progress_card.setObjectName("recordingCard")
        progress_layout = QVBoxLayout(self.progress_card)
        progress_layout.setContentsMargins(24, 22, 24, 24)
        progress_layout.setSpacing(12)
        self.progress_title = _label("", "sectionTitle", wrap=True)
        progress_layout.addWidget(self.progress_title)
        self.progress_detail = _label("", "muted", wrap=True)
        progress_layout.addWidget(self.progress_detail)
        self.progress_bar = QProgressBar()
        self.progress_bar.setAccessibleName("Speech model download progress")
        progress_layout.addWidget(self.progress_bar)
        actions = QHBoxLayout()
        actions.addStretch()
        self.cancel_button = QPushButton("Cancel download")
        self.cancel_button.setObjectName("dangerButton")
        self.cancel_button.clicked.connect(self._cancel)
        actions.addWidget(self.cancel_button)
        progress_layout.addLayout(actions)
        self.progress_card.hide()
        root.addWidget(self.progress_card)

        self.message_label = _label("", "muted", wrap=True)
        self.message_label.hide()
        root.addWidget(self.message_label)

        self.cards: dict[str, ModelCard] = {}
        for status in self.library.statuses():
            card = ModelCard(status)
            card.download_requested.connect(self._start_download)
            self.cards[status.model_name] = card
            root.addWidget(card)
        root.addStretch()

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(300)
        self.poll_timer.timeout.connect(self.refresh)

    def refresh(self) -> None:
        progress = self.library.progress()
        for status in self.library.statuses():
            card = self.cards.get(status.model_name)
            if card is not None:
                card.set_status(status, download_active=progress.active)
        self._show_progress(progress)
        if progress.active != self._was_active:
            self._was_active = progress.active
            self.download_activity_changed.emit(progress.active)
        if progress.active:
            if not self.poll_timer.isActive():
                self.poll_timer.start()
        else:
            self.poll_timer.stop()

    def _show_progress(self, progress: ModelDownloadProgress) -> None:
        title = MODEL_TITLES.get(progress.model_name, progress.model_name)
        self.progress_card.setVisible(progress.active)
        if progress.state is ModelDownloadState.CONTACTING:
            self.progress_bar.setRange(0, 0)
            self.progress_title.setText(f"Connecting to download the {title} model")
            self.progress_detail.setText(
                "Contacting the model server (huggingface.co). If this does not move within "
                "a minute, the network may be blocking it; cancel and try another connection."
            )
        elif progress.state is ModelDownloadState.DOWNLOADING:
            total = max(progress.total_bytes, 1)
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(min(100, round(progress.downloaded_bytes * 100 / total)))
            self.progress_title.setText(f"Downloading the {title} model")
            self.progress_detail.setText(
                f"{_size_text(progress.downloaded_bytes)} of {_size_text(progress.total_bytes)}. "
                "You can cancel and resume later; finished parts are kept."
            )
        if progress.state is ModelDownloadState.COMPLETED:
            self._show_message(f"The {title} model is ready to use.")
        elif progress.state is ModelDownloadState.CANCELLED:
            self._show_message("Download cancelled. Press Download to resume.")
        elif progress.state is ModelDownloadState.FAILED:
            self._show_message(progress.error or "The download failed.")
        elif progress.active:
            self.message_label.hide()

    def _show_message(self, text: str) -> None:
        self.message_label.setText(text)
        self.message_label.show()

    def _start_download(self, model_name: str) -> None:
        try:
            self.library.start_download(model_name)
        except ModelLibraryError as error:
            self._show_message(str(error))
            return
        self.cancel_button.setEnabled(True)
        self.refresh()

    def _cancel(self) -> None:
        self.cancel_button.setEnabled(False)
        self.progress_detail.setText("Cancelling; stopping at the next safe point…")
        self.library.cancel()
