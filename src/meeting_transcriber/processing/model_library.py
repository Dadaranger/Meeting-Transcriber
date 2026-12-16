from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from meeting_transcriber.processing.model_download import MODEL_REPOSITORIES

# Files faster-whisper needs to load a converted model from a plain directory.
REQUIRED_MODEL_FILES = ("config.json", "model.bin", "tokenizer.json")

BUNDLED_MODEL_NAME = "small"
BUNDLED_MODEL_REVISION = "536b0662742c02347bc0e980a01041f333bce120"
BUNDLED_MODEL_FILES: Mapping[str, int] = {
    "config.json": 2_370,
    "model.bin": 483_546_902,
    "tokenizer.json": 2_203_239,
    "vocabulary.txt": 459_861,
}
BUNDLED_MODEL_SHA256: Mapping[str, str] = {
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
}

APPROXIMATE_MODEL_BYTES: Mapping[str, int] = {
    "small": 490 * 1024 * 1024,
    "medium": 1_530 * 1024 * 1024,
    "large-v3": 3_090 * 1024 * 1024,
}


class ModelAvailability(StrEnum):
    INCLUDED = "included"
    DOWNLOADED = "downloaded"
    NOT_DOWNLOADED = "not_downloaded"


@dataclass(frozen=True, slots=True)
class ModelStatus:
    model_name: str
    availability: ModelAvailability
    approximate_bytes: int

    @property
    def ready(self) -> bool:
        return self.availability is not ModelAvailability.NOT_DOWNLOADED


def _is_complete_model_directory(directory: Path) -> bool:
    try:
        return all((directory / name).is_file() for name in REQUIRED_MODEL_FILES)
    except OSError:
        return False


def bundled_model_directory(model_name: str, bundled_root: Path | None) -> Path | None:
    """Return the model directory shipped inside the app, when it is present and complete."""

    if bundled_root is None or model_name not in MODEL_REPOSITORIES:
        return None
    directory = bundled_root / model_name
    return directory if _is_complete_model_directory(directory) else None


def cached_model_available(model_name: str, model_cache: Path) -> bool:
    """Return whether a complete snapshot of the model is in the download cache."""

    repository = MODEL_REPOSITORIES.get(model_name)
    if repository is None:
        return False
    snapshots = model_cache / f"models--{repository.replace('/', '--')}" / "snapshots"
    try:
        return any(_is_complete_model_directory(snapshot) for snapshot in snapshots.iterdir())
    except OSError:
        return False


def model_status(model_name: str, model_cache: Path, bundled_root: Path | None) -> ModelStatus:
    if bundled_model_directory(model_name, bundled_root) is not None:
        availability = ModelAvailability.INCLUDED
    elif cached_model_available(model_name, model_cache):
        availability = ModelAvailability.DOWNLOADED
    else:
        availability = ModelAvailability.NOT_DOWNLOADED
    return ModelStatus(model_name, availability, APPROXIMATE_MODEL_BYTES.get(model_name, 0))
