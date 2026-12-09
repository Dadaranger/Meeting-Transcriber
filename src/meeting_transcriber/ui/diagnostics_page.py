from __future__ import annotations

import platform
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, qVersion
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from meeting_transcriber.app.storage_health import DiskSpaceChecker
from meeting_transcriber.capture.devices import (
    AudioDeviceDiscovery,
    DeviceDiscoveryError,
)
from meeting_transcriber.capture.platform_backend import create_platform_capture_backend
from meeting_transcriber.infrastructure.paths import (
    default_log_directory,
    default_meetings_directory,
    default_models_directory,
)
from meeting_transcriber.processing.runtime_diagnostics import (
    inspect_diarization_runtime,
    inspect_transcription_runtime,
)
from meeting_transcriber.ui.scrolling import VerticalScrollContent
from meeting_transcriber.ui.widgets import make_label as _label


class DiagnosticCard(QFrame):
    def __init__(self, name: str, value: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("diagnosticCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 15, 18, 15)
        layout.setSpacing(5)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        layout.addWidget(_label(name, "muted"))
        self.value_label = _label(value, "diagnosticValue", wrap=True)
        self.value_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Minimum,
        )
        self.value_label.setMinimumWidth(0)
        self.value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.value_label)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)


class DiagnosticsPage(QWidget):
    setup_completed = Signal()
    meeting_folder_change_requested = Signal()
    log_folder_requested = Signal()

    def __init__(
        self,
        audio_backend: AudioDeviceDiscovery | None = None,
        model_root: Path | None = None,
        meeting_root: Path | None = None,
        parent: QWidget | None = None,
        log_directory: Path | None = None,
    ):
        super().__init__(parent)
        platform_capture = create_platform_capture_backend()
        self.audio_backend = audio_backend or platform_capture.devices
        self.model_root = model_root or default_models_directory()
        self.meeting_root = meeting_root or default_meetings_directory()
        self.log_directory = log_directory or default_log_directory()
        root = QVBoxLayout(self)
        root.setContentsMargins(38, 32, 38, 32)
        root.setSpacing(15)

        root.addWidget(_label("DIAGNOSTICS", "eyebrow"))
        root.addWidget(_label("Runtime information", "pageTitle"))
        root.addWidget(
            _label(
                "Check local readiness without recording audio or downloading a model.",
                "muted",
                wrap=True,
            )
        )
        root.addSpacing(6)

        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("diagnosticsScrollArea")
        self.scroll_area.setAccessibleName("Runtime readiness details")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_content = VerticalScrollContent()
        scroll_content.setObjectName("diagnosticsScrollContent")
        card_list = QVBoxLayout(scroll_content)
        card_list.setContentsMargins(0, 0, 10, 0)
        card_list.setSpacing(15)

        system_row = QHBoxLayout()
        system_row.setSpacing(15)
        self.operating_system_card = DiagnosticCard("Operating system", platform.platform())
        self.python_card = DiagnosticCard("Python", sys.version.split()[0])
        self.qt_card = DiagnosticCard("Qt", qVersion())
        for card in (self.operating_system_card, self.python_card, self.qt_card):
            system_row.addWidget(card, 1)
        card_list.addLayout(system_row)

        self.storage_card = DiagnosticCard(
            "Meeting storage",
            f"Not checked - current meeting folder:\n{self.meeting_root}",
        )
        card_list.addWidget(self.storage_card)
        self.choose_meeting_folder_button = QPushButton("Choose meeting folder")
        self.choose_meeting_folder_button.setAccessibleName("Choose meeting storage folder")
        self.choose_meeting_folder_button.clicked.connect(self.meeting_folder_change_requested.emit)
        card_list.addWidget(
            self.choose_meeting_folder_button,
            0,
            Qt.AlignmentFlag.AlignLeft,
        )
        self.transcription_card = DiagnosticCard(
            "Offline transcription runtime",
            "Not checked - run readiness checks to inspect local dependencies and model cache.",
        )
        card_list.addWidget(self.transcription_card)
        self.audio_card = DiagnosticCard(
            f"Capture devices ({platform_capture.display_name})",
            "Not checked - refresh to enumerate devices without recording.",
        )
        card_list.addWidget(self.audio_card)
        self.refresh_audio_button = QPushButton("Refresh audio devices")
        self.refresh_audio_button.setAccessibleName("Refresh desktop audio devices")
        self.refresh_audio_button.clicked.connect(self._refresh_audio_devices)
        card_list.addWidget(
            self.refresh_audio_button,
            0,
            Qt.AlignmentFlag.AlignLeft,
        )
        self.diarization_card = DiagnosticCard(
            "Remote-speaker runtime",
            "Not checked - refresh to inspect local dependencies and model cache.",
        )
        card_list.addWidget(self.diarization_card)
        self.refresh_diarization_button = QPushButton("Refresh speaker runtime")
        self.refresh_diarization_button.setAccessibleName("Refresh remote speaker runtime")
        self.refresh_diarization_button.clicked.connect(self._refresh_diarization_runtime)
        card_list.addWidget(
            self.refresh_diarization_button,
            0,
            Qt.AlignmentFlag.AlignLeft,
        )
        self.log_card = DiagnosticCard(
            "Diagnostic log",
            "Recording and transcription problems are written here. Share these files "
            f"when reporting an issue; access tokens are removed.\n{self.log_directory}",
        )
        card_list.addWidget(self.log_card)
        self.open_log_folder_button = QPushButton("Open log folder")
        self.open_log_folder_button.setAccessibleName("Open diagnostic log folder")
        self.open_log_folder_button.clicked.connect(self.log_folder_requested.emit)
        card_list.addWidget(
            self.open_log_folder_button,
            0,
            Qt.AlignmentFlag.AlignLeft,
        )
        self.scroll_area.setWidget(scroll_content)
        root.addWidget(self.scroll_area, 1)

        actions = QHBoxLayout()
        self.run_all_button = QPushButton("Run all readiness checks")
        self.run_all_button.setAccessibleName("Run all first-run readiness checks")
        self.run_all_button.clicked.connect(self.run_all_checks)
        actions.addWidget(self.run_all_button)
        actions.addStretch()
        self.finish_setup_button = QPushButton("Finish setup and go home")
        self.finish_setup_button.setObjectName("primaryButton")
        self.finish_setup_button.setAccessibleName("Complete first-run setup")
        self.finish_setup_button.clicked.connect(self.setup_completed.emit)
        actions.addWidget(self.finish_setup_button)
        root.addLayout(actions)

    def run_all_checks(self) -> None:
        self._refresh_storage()
        self._refresh_transcription_runtime()
        self._refresh_audio_devices()
        self._refresh_diarization_runtime()
        QTimer.singleShot(0, self._scroll_to_top)

    def _scroll_to_top(self) -> None:
        scroll_bar = self.scroll_area.verticalScrollBar()
        scroll_bar.setValue(scroll_bar.minimum())

    def _refresh_storage(self) -> None:
        try:
            status = DiskSpaceChecker(self.meeting_root).check()
        except OSError as error:
            self.storage_card.set_value(f"Storage check failed: {error}")
            return
        self.storage_card.set_value(f"{status.display_text}\nMeeting folder: {self.meeting_root}")

    def set_meeting_root(self, meeting_root: Path) -> None:
        self.meeting_root = meeting_root
        self._refresh_storage()

    def _refresh_transcription_runtime(self) -> None:
        self.transcription_card.set_value(inspect_transcription_runtime(self.model_root).summary)

    def _refresh_audio_devices(self) -> None:
        try:
            catalog = self.audio_backend.discover_devices()
        except DeviceDiscoveryError as error:
            self.audio_card.set_value(f"Audio discovery failed: {error}")
            return

        microphones = ", ".join(device.name for device in catalog.microphones) or "None"
        loopbacks = ", ".join(device.name for device in catalog.loopbacks) or "None"
        self.audio_card.set_value(f"Microphones: {microphones}\nSystem loopbacks: {loopbacks}")

    def _refresh_diarization_runtime(self) -> None:
        self.diarization_card.set_value(inspect_diarization_runtime(self.model_root).summary)
