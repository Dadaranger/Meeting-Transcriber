from __future__ import annotations

from pathlib import Path

from meeting_transcriber.processing.model_library import (
    BUNDLED_MODEL_FILES,
    BUNDLED_MODEL_NAME,
    ModelAvailability,
    bundled_model_directory,
    cached_model_available,
    model_status,
)


def write_model(directory: Path, *, skip: str | None = None) -> None:
    directory.mkdir(parents=True)
    for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
        if name != skip:
            (directory / name).write_bytes(b"x")


def test_bundled_model_requires_every_file_the_engine_loads(tmp_path: Path) -> None:
    write_model(tmp_path / "small")
    write_model(tmp_path / "medium", skip="model.bin")

    assert bundled_model_directory("small", tmp_path) == tmp_path / "small"
    assert bundled_model_directory("medium", tmp_path) is None
    assert bundled_model_directory("large-v3", tmp_path) is None
    assert bundled_model_directory("small", None) is None
    assert bundled_model_directory("../small", tmp_path) is None


def test_cached_model_is_detected_only_when_a_snapshot_is_complete(tmp_path: Path) -> None:
    snapshots = tmp_path / "models--Systran--faster-whisper-medium" / "snapshots"
    write_model(snapshots / "partial", skip="tokenizer.json")
    assert not cached_model_available("medium", tmp_path)

    write_model(snapshots / "complete")
    assert cached_model_available("medium", tmp_path)
    assert not cached_model_available("small", tmp_path)
    assert not cached_model_available("unknown", tmp_path)


def test_model_status_prefers_the_included_copy(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    bundled = tmp_path / "bundled"
    write_model(bundled / "small")
    write_model(cache / "models--Systran--faster-whisper-small" / "snapshots" / "a")
    write_model(cache / "models--Systran--faster-whisper-medium" / "snapshots" / "a")

    assert model_status("small", cache, bundled).availability is ModelAvailability.INCLUDED
    assert model_status("medium", cache, bundled).availability is ModelAvailability.DOWNLOADED
    missing = model_status("large-v3", cache, bundled)
    assert missing.availability is ModelAvailability.NOT_DOWNLOADED
    assert not missing.ready
    assert missing.approximate_bytes > 2 * 1024**3


def test_bundled_model_pin_covers_the_files_the_engine_needs() -> None:
    assert BUNDLED_MODEL_NAME == "small"
    assert {"config.json", "model.bin", "tokenizer.json"} <= set(BUNDLED_MODEL_FILES)
