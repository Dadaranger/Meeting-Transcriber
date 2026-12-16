from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Protocol

from meeting_transcriber.processing.engine import MODEL_PROFILES
from meeting_transcriber.processing.model_download import (
    ModelDownloadCancelled,
    ModelDownloadError,
    TranscriptionModelManager,
)
from meeting_transcriber.processing.model_library import ModelStatus, model_status

logger = logging.getLogger(__name__)


class ModelDownloadState(StrEnum):
    IDLE = "idle"
    CONTACTING = "contacting"
    DOWNLOADING = "downloading"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ModelDownloadProgress:
    state: ModelDownloadState = ModelDownloadState.IDLE
    model_name: str = ""
    downloaded_bytes: int = 0
    total_bytes: int = 0
    error: str | None = None

    @property
    def active(self) -> bool:
        return self.state in {ModelDownloadState.CONTACTING, ModelDownloadState.DOWNLOADING}


class ModelLibraryError(RuntimeError):
    """Raised when a model download cannot be started."""


class ModelLibrary(Protocol):
    @property
    def is_downloading(self) -> bool: ...

    def statuses(self) -> list[ModelStatus]: ...

    def start_download(self, model_name: str) -> None: ...

    def cancel(self) -> None: ...

    def progress(self) -> ModelDownloadProgress: ...


class _Downloader(Protocol):
    def ensure_available(
        self,
        model_name: str,
        *,
        cancel_requested: Callable[[], bool],
        progress_callback: Callable[[int, int], None],
    ) -> object: ...


class ModelLibraryService:
    """Report which speech models are ready and download one at a time in the background."""

    def __init__(
        self,
        model_cache: Path,
        bundled_models: Path | None = None,
        *,
        downloader: _Downloader | None = None,
    ):
        self.model_cache = model_cache
        self.bundled_models = bundled_models
        self._downloader = downloader or TranscriptionModelManager(model_cache)
        self._lock = Lock()
        self._cancel_event = Event()
        self._thread: Thread | None = None
        self._progress = ModelDownloadProgress()

    @property
    def is_downloading(self) -> bool:
        with self._lock:
            return self._progress.active

    def statuses(self) -> list[ModelStatus]:
        names = dict.fromkeys(profile.model_name for profile in MODEL_PROFILES.values())
        return [model_status(name, self.model_cache, self.bundled_models) for name in names]

    def progress(self) -> ModelDownloadProgress:
        with self._lock:
            return self._progress

    def start_download(self, model_name: str) -> None:
        with self._lock:
            if self._progress.active:
                raise ModelLibraryError("Another speech model is already downloading")
            self._cancel_event.clear()
            self._progress = ModelDownloadProgress(ModelDownloadState.CONTACTING, model_name)
            self._thread = Thread(
                target=self._run,
                args=(model_name,),
                name="model-download",
                daemon=True,
            )
            self._thread.start()

    def cancel(self) -> None:
        self._cancel_event.set()

    def wait(self, timeout_seconds: float = 30.0) -> ModelDownloadProgress:
        thread = self._thread
        if thread is not None:
            thread.join(timeout_seconds)
        return self.progress()

    def _update(self, downloaded_bytes: int, total_bytes: int) -> None:
        with self._lock:
            self._progress = replace(
                self._progress,
                state=ModelDownloadState.DOWNLOADING,
                downloaded_bytes=downloaded_bytes,
                total_bytes=total_bytes,
            )

    def _finish(self, state: ModelDownloadState, error: str | None = None) -> None:
        with self._lock:
            self._progress = replace(self._progress, state=state, error=error)

    def _run(self, model_name: str) -> None:
        logger.info("Speech model download started: %s", model_name)
        try:
            self._downloader.ensure_available(
                model_name,
                cancel_requested=self._cancel_event.is_set,
                progress_callback=self._update,
            )
        except ModelDownloadCancelled:
            logger.info("Speech model download cancelled: %s", model_name)
            self._finish(ModelDownloadState.CANCELLED)
        except ModelDownloadError as error:
            logger.warning("Speech model download failed: %s: %s", model_name, error)
            self._finish(ModelDownloadState.FAILED, str(error))
        except Exception:
            logger.exception("Speech model download crashed: %s", model_name)
            self._finish(
                ModelDownloadState.FAILED,
                f"Could not download speech model {model_name}. See the diagnostic log.",
            )
        else:
            logger.info("Speech model download completed: %s", model_name)
            self._finish(ModelDownloadState.COMPLETED)
