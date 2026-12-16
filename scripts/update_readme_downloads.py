"""Point the README download links at a published release tag.

Usage: python scripts/update_readme_downloads.py v0.1.6-preview.1 [README.md]
The release workflow runs this after publishing, so the links never name a release
that does not exist.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_TAG_PATTERN = re.compile(r"^v(\d+\.\d+\.\d+)(?:-[0-9A-Za-z.]+)?$")


def version_from_tag(tag: str) -> str:
    match = _TAG_PATTERN.match(tag)
    if match is None:
        raise ValueError(f"Not a release tag: {tag!r}")
    return match.group(1)


def update_download_links(readme: str, tag: str) -> str:
    version = version_from_tag(tag)
    readme = re.sub(r"(/releases/download/)v[^/\s)]+/", rf"\g<1>{tag}/", readme)
    readme = re.sub(r"(Meeting-Transcriber-)\d+\.\d+\.\d+(-)", rf"\g<1>{version}\g<2>", readme)
    readme = re.sub(r"(version )\d+\.\d+\.\d+( is ready)", rf"\g<1>{version}\g<2>", readme)
    return re.sub(
        r"(Meeting Transcriber )\d+\.\d+\.\d+( preview installer)",
        rf"\g<1>{version}\g<2>",
        readme,
    )


def main(arguments: list[str]) -> int:
    if not 2 <= len(arguments) <= 3:
        print(__doc__, file=sys.stderr)
        return 2
    path = Path(arguments[2]) if len(arguments) == 3 else Path("README.md")
    original = path.read_text(encoding="utf-8")
    updated = update_download_links(original, arguments[1])
    if updated != original:
        path.write_text(updated, encoding="utf-8", newline="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
