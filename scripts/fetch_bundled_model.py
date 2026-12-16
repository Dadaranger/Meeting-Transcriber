"""Download the speech model that ships inside the packaged app.

Fetches the pinned Fast model into build/bundled-models/<name>/ and verifies every
file's size (and the weights' SHA-256) so a release can never bundle a partial model.
Run through uv with the transcription extra:  uv run --extra transcription python
scripts/fetch_bundled_model.py
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

from meeting_transcriber.processing.model_download import MODEL_REPOSITORIES  # noqa: E402
from meeting_transcriber.processing.model_library import (  # noqa: E402
    BUNDLED_MODEL_FILES,
    BUNDLED_MODEL_NAME,
    BUNDLED_MODEL_REVISION,
    BUNDLED_MODEL_SHA256,
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _verified(directory: Path) -> bool:
    for name, size in BUNDLED_MODEL_FILES.items():
        path = directory / name
        if not path.is_file() or path.stat().st_size != size:
            return False
    return all(_sha256(directory / name) == digest for name, digest in BUNDLED_MODEL_SHA256.items())


def main() -> int:
    destination = REPOSITORY_ROOT / "build" / "bundled-models" / BUNDLED_MODEL_NAME
    if _verified(destination):
        print(f"Bundled model already present: {destination}")
        return 0

    import os

    os.environ["HF_HUB_DISABLE_XET"] = "1"
    from huggingface_hub import snapshot_download

    destination.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        MODEL_REPOSITORIES[BUNDLED_MODEL_NAME],
        revision=BUNDLED_MODEL_REVISION,
        local_dir=str(destination),
        allow_patterns=list(BUNDLED_MODEL_FILES),
    )
    if not _verified(destination):
        print(f"Bundled model failed size or checksum verification: {destination}", file=sys.stderr)
        return 1
    print(f"Bundled model ready: {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
