from __future__ import annotations

import logging
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from threading import Event, Thread

from meeting_transcriber.capture.chunks import WavChunkWriter
from meeting_transcriber.capture.devices import AudioDeviceKind
from meeting_transcriber.capture.levels import AudioLevelSnapshot, pcm16_peak
from meeting_transcriber.capture.manifest import CaptureManifest, CaptureManifestJournal
from meeting_transcriber.capture.streams import (
    AudioInputStream,
    AudioStreamError,
    AudioStreamFactory,
    SourceCaptureConfig,
)

logger = logging.getLogger(__name__)

DEFAULT_GAP_FILL_THRESHOLD_SECONDS = 0.25
"""Pad a source with silence once its frame timeline falls this far behind the clock."""

DEFAULT_MICROPHONE_STALL_SECONDS = 3.0
"""Report a microphone that has delivered no audio for this long while recording."""

_MAX_SILENCE_BLOCK_FRAMES = 48_000


@dataclass(frozen=True, slots=True)
class CaptureHealth:
    """Live capture status that the UI can poll while a meeting is recording."""

    failures: tuple[str, ...] = ()
    stalled_sources: tuple[AudioDeviceKind, ...] = ()

    @property
    def failed(self) -> bool:
        return bool(self.failures)


class CaptureCoordinatorState(StrEnum):
    IDLE = "idle"
    RECORDING = "recording"
    PAUSED = "paused"
    STOPPED = "stopped"


class _SourceWorker(Thread):
    def __init__(
        self,
        config: SourceCaptureConfig,
        stream: AudioInputStream,
        writer: WavChunkWriter,
        stop_event: Event,
        pause_event: Event,
        started_ns: int,
        clock: Callable[[], int],
        on_audio_level: Callable[[AudioLevelSnapshot], None] | None,
        gap_fill_threshold_seconds: float | None = DEFAULT_GAP_FILL_THRESHOLD_SECONDS,
    ):
        super().__init__(name=f"capture-{config.device.kind.value}", daemon=True)
        self.config = config
        self.stream = stream
        self.writer = writer
        self.stop_event = stop_event
        self.pause_event = pause_event
        self.paused = Event()
        self.started_ns = started_ns
        self.clock = clock
        self.on_audio_level = on_audio_level
        self.frames_read = 0
        self._segment_frames_read = 0
        self._segment_started_ns = started_ns
        self.stopped_ns: int | None = None
        self.errors: list[str] = []
        self.padded_frames = 0
        self.last_audio_ns = started_ns
        audio_format = config.audio_format
        # Audio delivered now was captured slightly earlier; never pad inside that latency.
        self._latency_allowance_frames = 2 * config.frames_per_buffer
        self._gap_fill_threshold_frames: int | None = (
            None
            if gap_fill_threshold_seconds is None
            else max(
                round(audio_format.sample_rate * gap_fill_threshold_seconds),
                2 * self._latency_allowance_frames,
            )
        )

    def run(self) -> None:
        stopped_while_paused = False
        try:
            while not self.stop_event.is_set():
                if self.pause_event.is_set():
                    self.paused.set()
                    while self.pause_event.is_set() and not self.stop_event.wait(0.05):
                        pass
                    self.paused.clear()
                    if self.stop_event.is_set():
                        stopped_while_paused = True
                        break
                pcm = self.stream.read(self.config.frames_per_buffer)
                if not pcm:
                    # Some backends (notably WASAPI loopback) deliver nothing during silence.
                    # Pad only while the source is idle, never ahead of queued audio, so the
                    # next real audio keeps its true position in the meeting timeline.
                    self._fill_timeline_gap()
                    continue
                self.last_audio_ns = self.clock()
                frame_start_ns = self._segment_started_ns + self.config.audio_format.duration_ns(
                    self._segment_frames_read
                )
                if self.on_audio_level is not None:
                    with suppress(Exception):
                        self.on_audio_level(
                            AudioLevelSnapshot(
                                source=self.config.device.kind,
                                peak=pcm16_peak(pcm),
                                observed_monotonic_ns=self.clock(),
                            )
                        )
                self.writer.write_frames(pcm, frame_start_ns=frame_start_ns)
                frame_count = len(pcm) // self.config.audio_format.bytes_per_frame
                self.frames_read += frame_count
                self._segment_frames_read += frame_count
            if not stopped_while_paused and not self.errors:
                # Close a trailing silent stretch so both sources end at the stop time.
                self._fill_timeline_gap()
        except Exception as error:
            logger.exception("%s capture failed", self.config.device.kind.value)
            self._record_error(error)
            self.stop_event.set()
        finally:
            if self.padded_frames:
                logger.info(
                    "%s timeline padded with %.3f s of silence",
                    self.config.device.kind.value,
                    self.padded_frames / self.config.audio_format.sample_rate,
                )
            self.paused.clear()
            try:
                self.writer.close()
            except Exception as error:
                self._record_error(error)
            self.stopped_ns = self.clock()
            try:
                self.stream.stop()
            except Exception as error:
                self._record_error(error)
            finally:
                try:
                    self.stream.close()
                except Exception as error:
                    self._record_error(error)

    def _record_error(self, error: Exception) -> None:
        self.errors.append(f"{self.config.device.kind.value}: {type(error).__name__}: {error}")

    def resume_at(self, started_ns: int) -> None:
        if not self.paused.is_set():
            raise RuntimeError("Capture worker must be paused before its timeline can resume")
        self._segment_started_ns = started_ns
        self._segment_frames_read = 0
        self.last_audio_ns = started_ns

    def _fill_timeline_gap(self) -> None:
        threshold_frames = self._gap_fill_threshold_frames
        if threshold_frames is None:
            return
        audio_format = self.config.audio_format
        elapsed_ns = self.clock() - self._segment_started_ns
        expected_frames = elapsed_ns * audio_format.sample_rate // 1_000_000_000
        missing_frames = expected_frames - self._segment_frames_read
        if missing_frames < threshold_frames:
            return
        remaining = missing_frames - self._latency_allowance_frames
        while remaining > 0:
            block = min(remaining, _MAX_SILENCE_BLOCK_FRAMES)
            frame_start_ns = self._segment_started_ns + audio_format.duration_ns(
                self._segment_frames_read
            )
            self.writer.write_frames(
                bytes(block * audio_format.bytes_per_frame), frame_start_ns=frame_start_ns
            )
            self.frames_read += block
            self._segment_frames_read += block
            self.padded_frames += block
            remaining -= block


class DualSourceCapture:
    """Coordinate microphone and system-loopback capture on separate worker threads."""

    def __init__(
        self,
        session_id: str,
        session_directory: Path,
        configs: tuple[SourceCaptureConfig, SourceCaptureConfig],
        stream_factory: AudioStreamFactory,
        *,
        chunk_duration_seconds: float = 30.0,
        clock: Callable[[], int] = time.monotonic_ns,
        on_audio_level: Callable[[AudioLevelSnapshot], None] | None = None,
        gap_fill_threshold_seconds: float | None = DEFAULT_GAP_FILL_THRESHOLD_SECONDS,
        microphone_stall_seconds: float = DEFAULT_MICROPHONE_STALL_SECONDS,
    ):
        kinds = {config.device.kind for config in configs}
        expected_kinds = {AudioDeviceKind.MICROPHONE, AudioDeviceKind.SYSTEM_LOOPBACK}
        if kinds != expected_kinds:
            raise ValueError("Dual capture requires one microphone and one system loopback")
        self.session_id = session_id
        self.session_directory = session_directory
        self.configs = configs
        self.stream_factory = stream_factory
        self.chunk_duration_seconds = chunk_duration_seconds
        self.clock = clock
        self.on_audio_level = on_audio_level
        self.gap_fill_threshold_seconds = gap_fill_threshold_seconds
        self.microphone_stall_ns = round(microphone_stall_seconds * 1_000_000_000)
        self.state = CaptureCoordinatorState.IDLE
        self._stop_event = Event()
        self._pause_event = Event()
        self._workers: dict[AudioDeviceKind, _SourceWorker] = {}
        self._journal: CaptureManifestJournal | None = None

    def start(self) -> CaptureManifest:
        if self.state is not CaptureCoordinatorState.IDLE:
            raise RuntimeError("Dual-source capture has already started")

        streams: dict[AudioDeviceKind, AudioInputStream] = {}
        source_started_ns: dict[AudioDeviceKind, int] = {}
        try:
            for config in self.configs:
                streams[config.device.kind] = self.stream_factory.open_input(config)
            for config in self.configs:
                stream = streams[config.device.kind]
                stream.start()
                source_started_ns[config.device.kind] = self.clock()
        except Exception:
            self._close_unstarted_workers(streams)
            raise

        journal = CaptureManifestJournal(
            self.session_directory / "capture.json",
            self.session_id,
            self.configs,
            source_started_ns,
        )
        self._journal = journal
        audio_directory = self.session_directory / "audio"
        for config in self.configs:
            writer = WavChunkWriter(
                audio_directory,
                config.device.kind,
                config.audio_format,
                chunk_duration_seconds=self.chunk_duration_seconds,
                on_chunk_finalized=journal.record_chunk,
            )
            worker = _SourceWorker(
                config,
                streams[config.device.kind],
                writer,
                self._stop_event,
                self._pause_event,
                source_started_ns[config.device.kind],
                self.clock,
                self.on_audio_level,
                self.gap_fill_threshold_seconds,
            )
            self._workers[config.device.kind] = worker
            worker.start()

        self.state = CaptureCoordinatorState.RECORDING
        return journal.snapshot()

    def pause(self, *, timeout_seconds: float = 2.0) -> None:
        if self.state is not CaptureCoordinatorState.RECORDING:
            raise RuntimeError("Dual-source capture is not recording")
        if timeout_seconds <= 0:
            raise ValueError("Capture pause timeout must be positive")

        self._pause_event.set()
        deadline = time.monotonic() + timeout_seconds
        for source, worker in self._workers.items():
            remaining = max(0.0, deadline - time.monotonic())
            if not worker.paused.wait(remaining):
                self._pause_event.clear()
                raise AudioStreamError(f"{source.value} did not reach the pause boundary")

        try:
            for worker in self._workers.values():
                worker.stream.stop()
        except Exception as error:
            for worker in self._workers.values():
                with suppress(Exception):
                    worker.stream.start()
            self._pause_event.clear()
            raise AudioStreamError("Could not pause both audio streams") from error
        self.state = CaptureCoordinatorState.PAUSED

    def resume(self) -> None:
        if self.state is not CaptureCoordinatorState.PAUSED:
            raise RuntimeError("Dual-source capture is not paused")

        started_streams: list[AudioInputStream] = []
        try:
            for worker in self._workers.values():
                worker.stream.start()
                started_streams.append(worker.stream)
        except Exception as error:
            for stream in started_streams:
                with suppress(Exception):
                    stream.stop()
            raise AudioStreamError("Could not resume both audio streams") from error

        resumed_ns = self.clock()
        for worker in self._workers.values():
            worker.resume_at(resumed_ns)
        self._pause_event.clear()
        self.state = CaptureCoordinatorState.RECORDING

    def health(self) -> CaptureHealth:
        """Report source failures and a silent microphone without stopping capture."""

        if self.state not in {CaptureCoordinatorState.RECORDING, CaptureCoordinatorState.PAUSED}:
            return CaptureHealth()
        failures: list[str] = []
        stalled: list[AudioDeviceKind] = []
        now_ns = self.clock()
        for source, worker in self._workers.items():
            failures.extend(worker.errors)
            if not worker.is_alive() and not worker.errors:
                failures.append(f"{source.value}: capture worker stopped unexpectedly")
            if (
                source is AudioDeviceKind.MICROPHONE
                and self.state is CaptureCoordinatorState.RECORDING
                and worker.is_alive()
                and now_ns - worker.last_audio_ns > self.microphone_stall_ns
            ):
                stalled.append(source)
        return CaptureHealth(tuple(failures), tuple(stalled))

    def stop(self, *, timeout_seconds: float = 5.0) -> CaptureManifest:
        if (
            self.state
            not in {
                CaptureCoordinatorState.RECORDING,
                CaptureCoordinatorState.PAUSED,
            }
            or self._journal is None
        ):
            raise RuntimeError("Dual-source capture is not recording")
        if timeout_seconds <= 0:
            raise ValueError("Capture stop timeout must be positive")

        self._stop_event.set()
        self._pause_event.clear()
        errors: list[str] = []
        source_stopped_ns: dict[AudioDeviceKind, int] = {}
        for source, worker in self._workers.items():
            worker.join(timeout_seconds)
            if worker.is_alive():
                with suppress(Exception):
                    worker.stream.stop()
                worker.join(1.0)
            if worker.is_alive():
                errors.append(
                    f"{source.value}: capture worker did not stop after stream cancellation"
                )
            errors.extend(worker.errors)
            source_stopped_ns[source] = worker.stopped_ns or self.clock()

        manifest = self._journal.finish(source_stopped_ns, tuple(errors))
        self.state = CaptureCoordinatorState.STOPPED
        return manifest

    @staticmethod
    def _close_unstarted_workers(streams: dict[AudioDeviceKind, AudioInputStream]) -> None:
        for stream in streams.values():
            with suppress(Exception):  # best-effort startup rollback
                stream.stop()
            with suppress(Exception):  # best-effort startup rollback
                stream.close()
