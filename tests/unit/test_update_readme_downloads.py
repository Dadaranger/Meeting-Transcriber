from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "update_readme_downloads", REPOSITORY_ROOT / "scripts/update_readme_downloads.py"
)
assert _spec is not None and _spec.loader is not None
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)

BASE = "https://github.com/Dadaranger/Meeting-Transcriber/releases/download"


def test_links_names_and_banner_follow_the_release_tag() -> None:
    readme = (
        "> **Desktop preview:** version 0.1.5 is ready for testing.\n"
        f"[Download the Meeting Transcriber 0.1.5 preview installer]({BASE}/v0.1.5-preview.1/"
        "Meeting-Transcriber-0.1.5-Setup.exe)\n"
        f"[checksums]({BASE}/v0.1.5-preview.1/SHA256SUMS.txt)\n"
        "1. Download `Meeting-Transcriber-0.1.5-Setup.exe` from the link above.\n"
        "build_installer.ps1 -AppVersion 0.1.6\n"
    )

    updated = script.update_download_links(readme, "v0.2.0")

    assert "0.1.5" not in updated
    assert f"{BASE}/v0.2.0/Meeting-Transcriber-0.2.0-Setup.exe" in updated
    assert f"{BASE}/v0.2.0/SHA256SUMS.txt" in updated
    assert "version 0.2.0 is ready" in updated
    assert "-AppVersion 0.1.6" in updated
    assert script.update_download_links(updated, "v0.2.0") == updated


def test_the_real_readme_has_links_the_script_can_update() -> None:
    readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")

    updated = script.update_download_links(readme, "v9.8.7-preview.3")

    assert updated.count(f"{BASE}/v9.8.7-preview.3/") >= 5
    assert "Meeting-Transcriber-9.8.7-Setup.exe" in updated
    assert f"{BASE}/v0." not in updated


def test_non_release_tags_are_rejected() -> None:
    with pytest.raises(ValueError):
        script.update_download_links("", "main")
