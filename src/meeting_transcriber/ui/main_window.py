from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from meeting_transcriber import __version__
from meeting_transcriber.app.media_import_service import (
    MediaImportWorkflow,
    MeetingMediaImportService,
)
from meeting_transcriber.app.model_library_service import ModelLibrary, ModelLibraryService
from meeting_transcriber.app.recording_service import (
    MeetingRecordingService,
    RecordingWorkflow,
    RecordingWorkflowError,
)
from meeting_transcriber.app.review_service import MeetingReviewService, ReviewWorkflowError
from meeting_transcriber.app.session_service import (
    MeetingSessionService,
    SessionRecoveryError,
)
from meeting_transcriber.app.storage_health import DiskSpaceChecker, StorageHealth
from meeting_transcriber.app.transcription_service import (
    MeetingTranscriptionService,
    TranscriptionWorkflow,
    TranscriptionWorkflowError,
)
from meeting_transcriber.capture.devices import (
    AudioDeviceCatalog,
    AudioDeviceDiscovery,
    DeviceDiscoveryError,
)
from meeting_transcriber.capture.platform_backend import create_platform_capture_backend
from meeting_transcriber.capture.streams import AudioStreamFactory
from meeting_transcriber.domain.session import SessionState
from meeting_transcriber.domain.transcript import TranscriptionJobState, TranscriptionProfile
from meeting_transcriber.infrastructure.paths import (
    bundled_models_directory,
    default_application_settings_file,
    default_first_run_state_file,
    default_meetings_directory,
    default_models_directory,
)
from meeting_transcriber.processing.imported_media import (
    MEDIA_FILE_FILTER,
    ImportedMediaError,
)
from meeting_transcriber.storage.application_settings_store import ApplicationSettingsStore
from meeting_transcriber.storage.first_run_store import FirstRunStore
from meeting_transcriber.storage.meeting_notes_store import MeetingNotesStore
from meeting_transcriber.storage.review_store import ReviewStore
from meeting_transcriber.storage.session_store import SessionStore
from meeting_transcriber.storage.transcript_store import TranscriptStore
from meeting_transcriber.ui.diagnostics_page import DiagnosticsPage
from meeting_transcriber.ui.history_page import HistoryPage
from meeting_transcriber.ui.home_page import HomePage
from meeting_transcriber.ui.models_page import ModelsPage
from meeting_transcriber.ui.recording_page import RecordingPage
from meeting_transcriber.ui.review_page import TranscriptReviewPage
from meeting_transcriber.ui.transcription_page import TranscriptionPage
from meeting_transcriber.ui.widgets import make_label as _label

logger = logging.getLogger(__name__)


def open_local_folder(path: Path) -> bool:
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class MainWindow(QMainWindow):
    def __init__(
        self,
        session_service: MeetingSessionService | None = None,
        audio_backend: AudioDeviceDiscovery | None = None,
        recording_service: RecordingWorkflow | None = None,
        folder_opener: Callable[[Path], bool] | None = None,
        transcription_service: TranscriptionWorkflow | None = None,
        first_run_store: FirstRunStore | None = None,
        application_settings_store: ApplicationSettingsStore | None = None,
        audio_stream_factory: AudioStreamFactory | None = None,
        media_import_service: MediaImportWorkflow | None = None,
        log_directory: Path | None = None,
        model_library: ModelLibrary | None = None,
    ):
        super().__init__()
        uses_default_storage = session_service is None
        self.application_settings_store = application_settings_store or (
            ApplicationSettingsStore(default_application_settings_file())
            if uses_default_storage
            else None
        )
        meeting_root = (
            self.application_settings_store.meetings_directory(default_meetings_directory())
            if self.application_settings_store is not None
            else default_meetings_directory()
        )
        self.session_service = session_service or MeetingSessionService(SessionStore(meeting_root))
        migrated_meeting_directories: tuple[tuple[Path, Path], ...] = ()
        meeting_directory_migration_error: OSError | None = None
        try:
            migrated_meeting_directories = self.session_service.store.migrate_legacy_directories()
        except OSError as error:
            meeting_directory_migration_error = error
        platform_capture = create_platform_capture_backend()
        self.audio_backend = audio_backend or platform_capture.devices
        self.audio_stream_factory = audio_stream_factory or platform_capture.streams
        self.first_run_store = first_run_store or (
            FirstRunStore(default_first_run_state_file()) if uses_default_storage else None
        )
        self.folder_opener = folder_opener or open_local_folder
        self._owns_storage_services = (
            uses_default_storage
            and recording_service is None
            and transcription_service is None
            and media_import_service is None
        )
        self.notes_store = MeetingNotesStore(self.session_service.store.root)
        self.transcript_store = TranscriptStore(self.session_service.store.root)
        self.review_store = ReviewStore(self.session_service.store.root)
        self.review_service = MeetingReviewService(
            self.session_service,
            self.transcript_store,
            self.review_store,
            self.notes_store,
        )
        abandoned_sessions = self.session_service.recover_abandoned_recordings()
        self.recording_service = recording_service or MeetingRecordingService(
            self.session_service,
            self.audio_backend,
            self.audio_stream_factory,
        )
        self.transcription_service = transcription_service or MeetingTranscriptionService(
            self.session_service,
            self.transcript_store,
            default_models_directory(),
            review_store=self.review_store,
            bundled_models=bundled_models_directory(),
        )
        self.model_library = model_library or ModelLibraryService(
            default_models_directory(),
            bundled_models_directory(),
        )
        self.media_import_service = media_import_service or MeetingMediaImportService(
            self.session_service
        )
        recovered_transcriptions = self.transcription_service.recover_interrupted_jobs()
        self.setWindowTitle("Meeting Transcriber")
        self.setMinimumSize(960, 640)
        self.resize(1120, 720)

        shell = QWidget()
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        sidebar = self._build_sidebar()
        self.pages = QStackedWidget()
        self.home_page = HomePage()
        self.home_page.draft_requested.connect(self._create_draft)
        self.home_page.import_requested.connect(self._import_media)
        self.pages.addWidget(self.home_page)
        self.history_page = HistoryPage()
        self.history_page.refresh_requested.connect(self._refresh_history)
        self.history_page.open_folder_requested.connect(self._open_session_folder)
        self.history_page.open_notes_requested.connect(self._open_meeting_notes)
        self.history_page.review_requested.connect(self._open_review)
        self.history_page.recover_requested.connect(self._recover_session)
        self.history_page.transcribe_requested.connect(self._open_transcription)
        self.history_page.import_requested.connect(self._import_media)
        self.pages.addWidget(self.history_page)
        self.recording_page = RecordingPage()
        self.recording_page.begin_requested.connect(self._begin_recording)
        self.recording_page.preflight_requested.connect(self._begin_preflight)
        self.recording_page.preflight_stop_requested.connect(self._stop_preflight)
        self.recording_page.pause_requested.connect(self._pause_recording)
        self.recording_page.resume_requested.connect(self._resume_recording)
        self.recording_page.stop_requested.connect(self._stop_recording)
        self.recording_page.back_requested.connect(self._show_home)
        self.pages.addWidget(self.recording_page)
        self.transcription_page = TranscriptionPage()
        self.transcription_page.start_requested.connect(self._start_transcription)
        self.transcription_page.cancel_requested.connect(self._cancel_transcription)
        self.transcription_page.back_requested.connect(self._show_history)
        self.transcription_page.open_output_requested.connect(self._open_saved_output)
        self.pages.addWidget(self.transcription_page)
        self.review_page = TranscriptReviewPage()
        self.review_page.rename_requested.connect(self._rename_review_speaker)
        self.review_page.correction_requested.connect(self._correct_review_segment)
        self.review_page.assignment_requested.connect(self._assign_review_segment)
        self.review_page.structured_notes_requested.connect(self._save_reviewed_notes)
        self.review_page.open_notes_requested.connect(self._open_meeting_notes)
        self.review_page.back_requested.connect(self._show_history)
        self.pages.addWidget(self.review_page)
        self.diagnostics_page = DiagnosticsPage(
            self.audio_backend,
            meeting_root=self.session_service.store.root,
            log_directory=log_directory,
        )
        self.diagnostics_page.setup_completed.connect(self._complete_first_run_setup)
        self.diagnostics_page.meeting_folder_change_requested.connect(self._choose_meeting_folder)
        self.diagnostics_page.log_folder_requested.connect(self._open_log_folder)
        self.diagnostics_page.choose_meeting_folder_button.setEnabled(
            self._owns_storage_services and self.application_settings_store is not None
        )
        self.pages.addWidget(self.diagnostics_page)
        self.models_page = ModelsPage(self.model_library)
        self.models_page.download_activity_changed.connect(self._model_download_activity_changed)
        self.pages.addWidget(self.models_page)

        shell_layout.addWidget(sidebar)
        shell_layout.addWidget(self.pages, 1)
        self.setCentralWidget(shell)

        status = QStatusBar()
        if meeting_directory_migration_error is not None:
            status.showMessage(
                "Some meeting folders could not be renamed - existing meetings remain available"
            )
        elif migrated_meeting_directories:
            status.showMessage(
                f"Made {len(migrated_meeting_directories)} existing meeting folder(s) readable"
            )
        elif abandoned_sessions or recovered_transcriptions:
            status.showMessage(
                f"Recovered {len(abandoned_sessions)} recording and "
                f"{len(recovered_transcriptions)} transcription state(s)"
            )
        else:
            status.showMessage("Ready - local processing by default")
        self.global_recording_indicator = _label("● RECORDING", "recordingPill")
        self.global_recording_indicator.hide()
        status.addPermanentWidget(self.global_recording_indicator)
        self.setStatusBar(status)
        status.setAccessibleName("Application status")
        self.level_timer = QTimer(self)
        self.level_timer.setInterval(100)
        self.level_timer.timeout.connect(self._refresh_levels)
        self.preflight_timeout = QTimer(self)
        self.preflight_timeout.setSingleShot(True)
        self.preflight_timeout.setInterval(5_000)
        self.preflight_timeout.timeout.connect(self._stop_preflight)
        self.storage_timer = QTimer(self)
        self.storage_timer.setInterval(5_000)
        self.storage_timer.timeout.connect(self._refresh_storage_status)
        self.capture_health_timer = QTimer(self)
        self.capture_health_timer.setInterval(1_000)
        self.capture_health_timer.timeout.connect(self._check_capture_health)
        self._capture_stall_reported = False
        self._last_storage_health: StorageHealth | None = None
        self.transcription_timer = QTimer(self)
        self.transcription_timer.setInterval(250)
        self.transcription_timer.timeout.connect(self._poll_transcription)
        self.new_meeting_shortcut = QShortcut(QKeySequence("Ctrl+N"), self)
        self.new_meeting_shortcut.activated.connect(self._create_draft)
        self._ensure_control_accessible_names()
        if self.first_run_store is not None and not self.first_run_store.is_complete():
            self._show_diagnostics(run_checks=True)
            self.statusBar().showMessage(
                "First-run setup - review local readiness, then finish setup"
            )

    def _complete_first_run_setup(self) -> None:
        if self.first_run_store is not None:
            try:
                self.first_run_store.mark_complete()
            except OSError as error:
                QMessageBox.warning(self, "Setup state could not be saved", str(error))
                return
        self._show_home()
        self.statusBar().showMessage("First-run setup complete - ready for a meeting", 8_000)

    def _choose_meeting_folder(self) -> None:
        settings_store = self.application_settings_store
        if (
            not self._owns_storage_services
            or settings_store is None
            or self.recording_service.is_recording
            or self.recording_service.is_preflighting
            or self.transcription_service.is_processing
        ):
            return
        selected = QFileDialog.getExistingDirectory(
            self,
            "Choose meeting storage folder",
            str(self.session_service.store.root),
        )
        if not selected:
            return
        meeting_root = Path(selected).resolve()
        if meeting_root == self.session_service.store.root.resolve():
            return
        try:
            meeting_root.mkdir(parents=True, exist_ok=True)
            DiskSpaceChecker(meeting_root).check()
            abandoned_count, transcription_count = self._replace_storage_services(
                meeting_root,
                settings_store,
            )
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Meeting folder could not be changed", str(error))
            return
        self.diagnostics_page.set_meeting_root(meeting_root)
        status = "Meeting folder changed; existing meetings remain in their previous folder"
        if abandoned_count or transcription_count:
            status += (
                f"; recovered {abandoned_count} recording and "
                f"{transcription_count} transcription state(s)"
            )
        self.statusBar().showMessage(status, 10_000)

    def _replace_storage_services(
        self,
        meeting_root: Path,
        settings_store: ApplicationSettingsStore,
    ) -> tuple[int, int]:
        session_service = MeetingSessionService(SessionStore(meeting_root))
        transcript_store = TranscriptStore(meeting_root)
        review_store = ReviewStore(meeting_root)
        notes_store = MeetingNotesStore(meeting_root)
        recording_service = MeetingRecordingService(
            session_service,
            self.audio_backend,
            self.audio_stream_factory,
        )
        transcription_service = MeetingTranscriptionService(
            session_service,
            transcript_store,
            default_models_directory(),
            review_store=review_store,
            bundled_models=bundled_models_directory(),
        )
        abandoned_sessions = session_service.recover_abandoned_recordings()
        recovered_transcriptions = transcription_service.recover_interrupted_jobs()
        settings_store.set_meetings_directory(meeting_root)

        self.session_service = session_service
        self.notes_store = notes_store
        self.transcript_store = transcript_store
        self.review_store = review_store
        self.review_service = MeetingReviewService(
            session_service,
            transcript_store,
            review_store,
            notes_store,
        )
        self.recording_service = recording_service
        self.transcription_service = transcription_service
        self.media_import_service = MeetingMediaImportService(session_service)
        self._refresh_history()
        return len(abandoned_sessions), len(recovered_transcriptions)

    def _ensure_control_accessible_names(self) -> None:
        for button in self.findChildren(QPushButton):
            if not button.accessibleName():
                button.setAccessibleName(button.text().replace("&", ""))

    def _create_draft(self) -> None:
        title, accepted = QInputDialog.getText(
            self,
            "Create meeting draft",
            "Meeting title:",
            text="Untitled meeting",
        )
        if not accepted:
            return
        session = self.session_service.create_draft(title)
        try:
            catalog = self.recording_service.discover_devices()
        except DeviceDiscoveryError as error:
            catalog = AudioDeviceCatalog((), ())
            self.recording_page.load_session(session, catalog)
            self.recording_page.show_device_error(str(error))
        else:
            self.recording_page.load_session(session, catalog)
        self._last_storage_health = None
        self._refresh_storage_status()
        self.storage_timer.start()
        self.pages.setCurrentWidget(self.recording_page)
        self.statusBar().showMessage(f"Draft saved - review recording setup for {session.title}")

    def _import_media(self) -> None:
        if self.recording_service.is_recording or self.transcription_service.is_processing:
            return
        selected, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Import audio or video",
            "",
            MEDIA_FILE_FILTER,
        )
        if not selected:
            return
        source = Path(selected)
        title, accepted = QInputDialog.getText(
            self,
            "Name imported recording",
            "Session name:",
            text=source.stem or "Imported recording",
        )
        if not accepted:
            return
        confirmation = QMessageBox.question(
            self,
            "Confirm permission to transcribe",
            "Only import recordings you are authorized to use and transcribe. "
            "Do you confirm that you have permission to process this file?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if confirmation is not QMessageBox.StandardButton.Yes:
            return
        try:
            session = self.media_import_service.import_file(
                source,
                title=title,
                authorization_confirmed=True,
            )
        except (ImportedMediaError, OSError, ValueError) as error:
            self.statusBar().showMessage(f"Media import failed - {error}")
            QMessageBox.warning(self, "Media could not be imported", str(error))
            return
        self._refresh_history()
        self._open_transcription(session.session_id)
        self.statusBar().showMessage(
            f"Imported {source.name} - configure private offline transcription",
            10_000,
        )

    def _begin_recording(
        self,
        session_id: str,
        microphone_id: str,
        loopback_id: str,
    ) -> None:
        try:
            session = self.recording_service.start(
                session_id,
                microphone_id,
                loopback_id,
                consent_confirmed=self.recording_page.consent_checkbox.isChecked(),
            )
        except RecordingWorkflowError as error:
            self._refresh_storage_status()
            self.statusBar().showMessage(f"Recording did not start - {error}")
            QMessageBox.critical(self, "Recording could not start", str(error))
            return

        self.recording_page.show_recording(session)
        self._refresh_levels()
        self.level_timer.start()
        self._capture_stall_reported = False
        self.capture_health_timer.start()
        self.global_recording_indicator.setText("● RECORDING")
        self.global_recording_indicator.show()
        self._set_navigation_enabled(False)
        self.statusBar().showMessage(f"Recording - {session.title}")

    def _begin_preflight(
        self,
        session_id: str,
        microphone_id: str,
        loopback_id: str,
    ) -> None:
        try:
            self.recording_service.start_preflight(
                session_id,
                microphone_id,
                loopback_id,
                consent_confirmed=self.recording_page.consent_checkbox.isChecked(),
            )
        except RecordingWorkflowError as error:
            self.statusBar().showMessage(f"Source test did not start - {error}")
            QMessageBox.warning(self, "Audio source test could not start", str(error))
            return

        self.recording_page.show_preflight(True)
        self._refresh_levels()
        self.level_timer.start()
        self.preflight_timeout.start()
        self.statusBar().showMessage(
            "Testing microphone and system audio for five seconds - no audio is saved"
        )

    def _stop_preflight(self) -> None:
        if not self.recording_service.is_preflighting:
            return
        try:
            self.recording_service.stop_preflight()
        except RecordingWorkflowError as error:
            self.statusBar().showMessage(f"Source test ended with an error - {error}")
            QMessageBox.warning(self, "Audio source test ended", str(error))
        else:
            self.statusBar().showMessage("Source test complete - no audio was saved", 8_000)
        finally:
            self.preflight_timeout.stop()
            self.level_timer.stop()
            self.recording_page.show_preflight(False)

    def _pause_recording(self) -> None:
        try:
            session = self.recording_service.pause()
        except RecordingWorkflowError as error:
            self.statusBar().showMessage(f"Recording could not pause - {error}")
            QMessageBox.critical(self, "Recording could not pause", str(error))
            return
        self.level_timer.stop()
        self.recording_page.show_paused()
        self.global_recording_indicator.setText("Ⅱ PAUSED")
        self.statusBar().showMessage(f"Paused - {session.title}")

    def _resume_recording(self) -> None:
        try:
            session = self.recording_service.resume()
        except RecordingWorkflowError as error:
            self.statusBar().showMessage(f"Recording could not resume - {error}")
            QMessageBox.critical(self, "Recording could not resume", str(error))
            return
        self.recording_page.show_resumed()
        self.global_recording_indicator.setText("● RECORDING")
        self.level_timer.start()
        self.statusBar().showMessage(f"Recording - {session.title}")

    def _check_capture_health(self) -> None:
        if not self.recording_service.is_recording:
            self.capture_health_timer.stop()
            return
        health = self.recording_service.capture_health()
        if health.failed:
            logger.error("Stopping recording after capture failure: %s", "; ".join(health.failures))
            self._stop_recording(failure_reason="; ".join(health.failures))
            return
        stalled = bool(health.stalled_sources)
        if stalled and not self._capture_stall_reported:
            names = ", ".join(source.value.replace("_", " ") for source in health.stalled_sources)
            message = (
                f"No audio is arriving from the {names}. Check that the device is still "
                "connected and not muted; recording continues."
            )
            logger.warning("Capture stalled: %s", names)
            self.recording_page.show_capture_warning(message)
            self.statusBar().showMessage(message)
        elif not stalled and self._capture_stall_reported:
            logger.info("Capture resumed after a stall")
            self.recording_page.show_capture_warning(None)
            self.statusBar().showMessage("Audio is arriving again - recording continues", 10_000)
        self._capture_stall_reported = stalled

    def _stop_recording(self, failure_reason: str | None = None) -> None:
        self.capture_health_timer.stop()
        try:
            result = self.recording_service.stop()
        except RecordingWorkflowError as error:
            self.statusBar().showMessage(f"Recording interrupted - {error}")
            QMessageBox.critical(self, "Recording was interrupted", str(error))
        else:
            if result.session.state is SessionState.INTERRUPTED:
                self.statusBar().showMessage(
                    f"Recording interrupted - recoverable audio retained for {result.session.title}"
                )
                detail = (
                    "Recording stopped automatically because an audio source failed:\n"
                    f"{failure_reason}\n\n"
                    "Audio captured before the failure was kept. You can recover and "
                    "transcribe it from History, then start a new recording."
                    if failure_reason
                    else "The capture reported an interruption. Recoverable audio and "
                    "diagnostics were retained locally."
                )
                QMessageBox.warning(self, "Recording interrupted", detail)
            else:
                self.statusBar().showMessage(
                    f"Recording saved locally - {result.session.title}",
                    10_000,
                )
                QMessageBox.information(
                    self,
                    "Recording saved",
                    "Microphone and system-audio chunks were finalized locally.",
                )
        finally:
            self.level_timer.stop()
            self.storage_timer.stop()
            self.recording_page.recording_finished()
            self.global_recording_indicator.hide()
            self._set_navigation_enabled(True)
            self.pages.setCurrentWidget(self.home_page)

    def _show_home(self) -> None:
        if not self.recording_service.is_recording:
            self.storage_timer.stop()
            self.pages.setCurrentWidget(self.home_page)
            self.home_button.setChecked(True)

    def _show_history(self) -> None:
        if self.recording_service.is_recording or self.transcription_service.is_processing:
            return
        self.storage_timer.stop()
        self._refresh_history()
        self.pages.setCurrentWidget(self.history_page)
        self.history_button.setChecked(True)

    def _show_diagnostics(self, *, run_checks: bool = False) -> None:
        if self.recording_service.is_recording or self.transcription_service.is_processing:
            return
        self.storage_timer.stop()
        self.pages.setCurrentWidget(self.diagnostics_page)
        self.diagnostics_button.setChecked(True)
        if run_checks:
            self.diagnostics_page.run_all_checks()

    def _show_models(self) -> None:
        if self.recording_service.is_recording or self.transcription_service.is_processing:
            return
        self.storage_timer.stop()
        self.models_page.refresh()
        self.pages.setCurrentWidget(self.models_page)
        self.models_button.setChecked(True)

    def _model_download_activity_changed(self, active: bool) -> None:
        # Keep the user on the Models page so a transcription cannot start mid-download.
        self._set_navigation_enabled(not active)
        self.statusBar().showMessage(
            "Downloading a speech model" if active else "Speech model download finished",
            0 if active else 8_000,
        )

    def _open_transcription(self, session_id: str) -> None:
        if (
            self.recording_service.is_recording
            or self.transcription_service.is_processing
            or self.model_library.is_downloading
        ):
            return
        session = self.session_service.get_session(session_id)
        self.transcription_page.set_model_statuses(self.model_library.statuses())
        self.transcription_page.load_session(
            session,
            self.transcription_service.job_for(session_id),
        )
        notes_path = self.notes_store.notes_file(session_id)
        self.transcription_page.set_output_path(notes_path if notes_path.is_file() else None)
        self.pages.setCurrentWidget(self.transcription_page)
        self.history_button.setChecked(False)
        self.statusBar().showMessage(f"Configure offline transcription - {session.title}")

    def _start_transcription(
        self,
        session_id: str,
        profile_value: str,
        language: str,
        hotwords: str,
        allow_download: bool,
        separate_remote_speakers: bool,
        min_remote_speakers: int,
        max_remote_speakers: int,
        diarization_allow_download: bool,
        diarization_access_token: str,
    ) -> None:
        try:
            profile = TranscriptionProfile(profile_value)
            job = self.transcription_service.start(
                session_id,
                profile=profile,
                language=language or None,
                hotwords=hotwords or None,
                allow_download=allow_download,
                separate_remote_speakers=separate_remote_speakers,
                min_remote_speakers=min_remote_speakers or None,
                max_remote_speakers=max_remote_speakers or None,
                diarization_allow_download=diarization_allow_download,
                diarization_access_token=diarization_access_token or None,
            )
        except (TranscriptionWorkflowError, ValueError) as error:
            self.statusBar().showMessage(f"Transcription did not start - {error}")
            QMessageBox.warning(self, "Transcription could not start", str(error))
            return
        self.transcription_page.reset_cancel_control()
        self.transcription_page.set_output_path(None)
        self.transcription_page.show_job(job)
        self.transcription_timer.start()
        self._set_navigation_enabled(False)
        self.statusBar().showMessage("Offline transcription started")

    def _cancel_transcription(self) -> None:
        try:
            self.transcription_service.cancel()
        except TranscriptionWorkflowError as error:
            QMessageBox.warning(self, "Transcription could not cancel", str(error))
            return
        self.transcription_page.set_cancelling()
        self.statusBar().showMessage("Transcription cancellation requested")

    def _poll_transcription(self) -> None:
        job = self.transcription_service.current_job()
        if job is None:
            return
        self.transcription_page.show_job(job)
        if job.state in {
            TranscriptionJobState.PENDING,
            TranscriptionJobState.PREPARING,
            TranscriptionJobState.TRANSCRIBING,
            TranscriptionJobState.DIARIZING,
        }:
            return
        self.transcription_timer.stop()
        self._set_navigation_enabled(True)
        self._refresh_history()
        if job.state is TranscriptionJobState.COMPLETED:
            notes_path = self.notes_store.notes_file(job.session_id)
            self.transcription_page.set_output_path(notes_path if notes_path.is_file() else None)
            status = "Transcript and readable TXT meeting notes saved"
            if job.warning:
                status += "; remote-speaker separation was unavailable"
            self.statusBar().showMessage(status, 10_000)
            QMessageBox.information(
                self,
                "Transcription complete"
                if not job.warning
                else "Transcription complete with warning",
                f"The readable transcript was saved here:\n{notes_path}\n\n"
                "Use Open saved TXT on this page to open it directly."
                + (f"\n\n{job.warning}" if job.warning else ""),
            )
        elif job.state is TranscriptionJobState.CANCELLED:
            self.statusBar().showMessage("Transcription cancelled; recording preserved", 10_000)
        else:
            self.statusBar().showMessage(f"Transcription failed - {job.error}")
            QMessageBox.warning(self, "Transcription failed", job.error or "Unknown error")

    def _refresh_history(self) -> None:
        sessions = self.session_service.recent_sessions()
        recoverable_ids = frozenset(
            session.session_id
            for session in sessions
            if self.session_service.has_recoverable_audio(session.session_id)
        )
        notes_ids = frozenset(
            session.session_id
            for session in sessions
            if self.notes_store.notes_file(session.session_id).is_file()
        )
        transcript_ids = frozenset(
            session.session_id
            for session in sessions
            if self.transcript_store.transcript_file(session.session_id).is_file()
        )
        self.history_page.load_sessions(sessions, recoverable_ids, notes_ids, transcript_ids)

    def _open_log_folder(self) -> None:
        directory = self.diagnostics_page.log_directory
        with suppress(OSError):
            directory.mkdir(parents=True, exist_ok=True)
        if self.folder_opener(directory):
            self.statusBar().showMessage(f"Opened log folder - {directory}", 8_000)
            return
        QMessageBox.warning(
            self,
            "Log folder could not be opened",
            f"Open this folder manually:\n{directory}",
        )

    def _open_session_folder(self, session_id: str) -> None:
        directory = self.session_service.session_directory(session_id)
        if self.folder_opener(directory):
            self.statusBar().showMessage(f"Opened meeting folder - {directory}", 8_000)
            return
        self.statusBar().showMessage(f"Could not open meeting folder - {directory}")
        QMessageBox.warning(
            self,
            "Meeting folder could not be opened",
            f"Open this folder manually:\n{directory}",
        )

    def _open_meeting_notes(self, session_id: str) -> None:
        notes_path = self.notes_store.notes_file(session_id)
        if notes_path.is_file() and self.folder_opener(notes_path):
            self.statusBar().showMessage(f"Opened meeting notes - {notes_path}", 8_000)
            return
        self.statusBar().showMessage(f"Could not open meeting notes - {notes_path}")
        QMessageBox.warning(
            self,
            "Meeting notes could not be opened",
            f"Open this file manually:\n{notes_path}",
        )

    def _open_saved_output(self, path_value: str) -> None:
        output_path = Path(path_value)
        if output_path.is_file() and self.folder_opener(output_path):
            self.statusBar().showMessage(f"Opened saved transcript - {output_path}", 8_000)
            return
        self.statusBar().showMessage(f"Could not open saved transcript - {output_path}")
        QMessageBox.warning(
            self,
            "Saved transcript could not be opened",
            f"Open this file manually:\n{output_path}",
        )

    def _open_review(self, session_id: str) -> None:
        if self.recording_service.is_recording or self.transcription_service.is_processing:
            return
        try:
            snapshot = self.review_service.load(session_id)
            session = self.session_service.get_session(session_id)
        except (ReviewWorkflowError, OSError, ValueError) as error:
            QMessageBox.warning(self, "Transcript review could not open", str(error))
            self.statusBar().showMessage(f"Review could not open - {error}")
            return
        self.review_page.load_snapshot(session, snapshot)
        self.pages.setCurrentWidget(self.review_page)
        self.history_button.setChecked(False)
        self.statusBar().showMessage(f"Reviewing transcript - {session.title}")

    def _rename_review_speaker(
        self,
        session_id: str,
        speaker_id: str,
        display_name: str,
    ) -> None:
        selected_segment = self.review_page.selected_segment_id()
        try:
            snapshot = self.review_service.rename_speaker(
                session_id,
                speaker_id,
                display_name,
            )
        except ReviewWorkflowError as error:
            QMessageBox.warning(self, "Speaker name could not be saved", str(error))
            return
        self.review_page.load_snapshot(
            self.session_service.get_session(session_id),
            snapshot,
            selected_speaker_id=speaker_id,
            selected_segment_id=selected_segment,
            saved_message="Speaker name saved.",
        )
        self.statusBar().showMessage("Speaker name and meeting notes updated", 8_000)

    def _correct_review_segment(
        self,
        session_id: str,
        segment_id: str,
        text: str,
    ) -> None:
        selected_speaker = self.review_page.selected_speaker_id()
        try:
            snapshot = self.review_service.correct_segment(session_id, segment_id, text)
        except ReviewWorkflowError as error:
            QMessageBox.warning(self, "Transcript correction could not be saved", str(error))
            return
        self.review_page.load_snapshot(
            self.session_service.get_session(session_id),
            snapshot,
            selected_speaker_id=selected_speaker,
            selected_segment_id=segment_id,
            saved_message="Transcript correction saved.",
        )
        self.statusBar().showMessage("Transcript correction and meeting notes updated", 8_000)

    def _assign_review_segment(
        self,
        session_id: str,
        segment_id: str,
        speaker_id: str,
    ) -> None:
        selected_speaker = self.review_page.selected_speaker_id()
        try:
            snapshot = self.review_service.assign_segment(session_id, segment_id, speaker_id)
        except ReviewWorkflowError as error:
            QMessageBox.warning(self, "Speaker assignment could not be saved", str(error))
            return
        self.review_page.load_snapshot(
            self.session_service.get_session(session_id),
            snapshot,
            selected_speaker_id=selected_speaker,
            selected_segment_id=segment_id,
            saved_message="Speaker assignment saved.",
        )
        self.statusBar().showMessage("Speaker assignment and meeting notes updated", 8_000)

    def _save_reviewed_notes(
        self,
        session_id: str,
        summary: str,
        decisions: str,
        action_items: str,
    ) -> None:
        selected_speaker = self.review_page.selected_speaker_id()
        selected_segment = self.review_page.selected_segment_id()
        try:
            snapshot = self.review_service.update_structured_notes(
                session_id,
                summary,
                decisions,
                action_items,
            )
        except ReviewWorkflowError as error:
            QMessageBox.warning(self, "Reviewed notes could not be saved", str(error))
            return
        self.review_page.load_snapshot(
            self.session_service.get_session(session_id),
            snapshot,
            selected_speaker_id=selected_speaker,
            selected_segment_id=selected_segment,
            saved_message="Reviewed meeting notes saved.",
        )
        self.statusBar().showMessage("Reviewed TXT notes updated", 8_000)

    def _recover_session(self, session_id: str) -> None:
        try:
            recovered = self.session_service.recover_interrupted_session(session_id)
        except SessionRecoveryError as error:
            QMessageBox.warning(self, "Session could not be recovered", str(error))
            self.statusBar().showMessage(f"Recovery failed - {error}")
            self._refresh_history()
            return
        self._refresh_history()
        self.statusBar().showMessage(f"Recovered finalized audio - {recovered.title}", 10_000)
        QMessageBox.information(
            self,
            "Recording recovered",
            "Finalized audio chunks are ready for the transcription milestone.",
        )

    def _set_navigation_enabled(self, enabled: bool) -> None:
        self.home_button.setEnabled(enabled)
        self.history_button.setEnabled(enabled)
        self.diagnostics_button.setEnabled(enabled)
        self.models_button.setEnabled(enabled)

    def _refresh_levels(self) -> None:
        levels = self.recording_service.latest_levels()
        self.recording_page.update_levels(levels.microphone, levels.system_audio)

    def _refresh_storage_status(self) -> None:
        try:
            status = self.recording_service.storage_status()
        except OSError as error:
            self.recording_page.show_storage_error(str(error))
            return
        self.recording_page.update_storage(status)
        if (
            self.recording_service.is_recording
            and status.health is not StorageHealth.HEALTHY
            and status.health is not self._last_storage_health
        ):
            self.statusBar().showMessage(status.display_text, 10_000)
        self._last_storage_health = status.health

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.recording_service.is_preflighting:
            self._stop_preflight()
        if self.model_library.is_downloading:
            # Finished parts stay in the cache, so the download resumes next time.
            self.model_library.cancel()
        if self.transcription_service.is_processing:
            answer = QMessageBox.question(
                self,
                "Cancel transcription and close?",
                "Transcription is still running. Request cancellation and close the app? "
                "The recording and completed preparation files will remain recoverable.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer is QMessageBox.StandardButton.No:
                event.ignore()
                return
            with suppress(TranscriptionWorkflowError):
                self.transcription_service.cancel()
            event.accept()
            return
        if not self.recording_service.is_recording:
            super().closeEvent(event)
            return

        answer = QMessageBox.question(
            self,
            "Stop recording and close?",
            "The meeting is still recording. Stop and finalize both audio sources before closing?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer is QMessageBox.StandardButton.No:
            event.ignore()
            return
        self._stop_recording()
        event.accept()

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(250)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 22, 18, 20)
        layout.setSpacing(10)

        brand_row = QHBoxLayout()
        brand = _label("MT", "brandMark")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand.setFixedSize(42, 42)
        brand_row.addWidget(brand)
        brand_text = QVBoxLayout()
        product = _label("Meeting Transcriber", "sectionTitle", wrap=True)
        product.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        brand_text.addWidget(product)
        brand_text.addWidget(_label(f"Private meeting notes · v{__version__}", "muted", wrap=True))
        brand_row.addLayout(brand_text)
        layout.addLayout(brand_row)
        layout.addSpacing(22)

        self.home_button = QPushButton("Home")
        self.history_button = QPushButton("History")
        self.diagnostics_button = QPushButton("Diagnostics")
        self.models_button = QPushButton("Models")
        self.home_button.setShortcut(QKeySequence("Alt+1"))
        self.history_button.setShortcut(QKeySequence("Alt+2"))
        self.diagnostics_button.setShortcut(QKeySequence("Alt+3"))
        self.models_button.setShortcut(QKeySequence("Alt+4"))
        self.home_button.setToolTip("Home (Alt+1)")
        self.history_button.setToolTip("History (Alt+2)")
        self.diagnostics_button.setToolTip("Diagnostics (Alt+3)")
        self.models_button.setToolTip("Speech models (Alt+4)")
        for button in (
            self.home_button,
            self.history_button,
            self.diagnostics_button,
            self.models_button,
        ):
            button.setCheckable(True)
            button.setAutoExclusive(True)
            layout.addWidget(button)
        self.home_button.setChecked(True)
        self.home_button.clicked.connect(self._show_home)
        self.history_button.clicked.connect(self._show_history)
        self.diagnostics_button.clicked.connect(lambda: self._show_diagnostics())
        self.models_button.clicked.connect(self._show_models)

        layout.addStretch()
        privacy = _label(
            "Audio stays on this computer unless you explicitly choose otherwise.",
            "muted",
            wrap=True,
        )
        layout.addWidget(privacy)
        return sidebar
