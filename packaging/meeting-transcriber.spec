# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

repository_root = Path(SPECPATH).parent
source_root = repository_root / "src"
asset_root = source_root / "meeting_transcriber" / "assets"

faster_whisper_datas, faster_whisper_binaries, faster_whisper_imports = collect_all(
    "faster_whisper"
)
ctranslate_datas, ctranslate_binaries, ctranslate_imports = collect_all("ctranslate2")
av_datas, av_binaries, av_imports = collect_all("av")

bundled_model_root = repository_root / "build" / "bundled-models"
bundled_model_files = sorted(
    path
    for path in bundled_model_root.glob("*/*")
    if path.is_file() and not path.name.startswith(".")
)
if not any(path.name == "model.bin" for path in bundled_model_files):
    raise FileNotFoundError(
        "The bundled speech model is missing; run scripts/fetch_bundled_model.py first."
    )
bundled_model_datas = [
    (str(path), f"meeting_transcriber/bundled_models/{path.parent.name}")
    for path in bundled_model_files
]

analysis = Analysis(
    [str(source_root / "meeting_transcriber" / "__main__.py")],
    pathex=[str(source_root)],
    binaries=faster_whisper_binaries + ctranslate_binaries + av_binaries,
    datas=(
        [(str(asset_root / "meeting-transcriber.svg"), "meeting_transcriber/assets")]
        + bundled_model_datas
        + faster_whisper_datas
        + ctranslate_datas
        + av_datas
    ),
    hiddenimports=faster_whisper_imports + ctranslate_imports + av_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pyannote", "torch", "torchaudio", "hf_xet"],
    noarchive=False,
    optimize=1,
)
python_archive = PYZ(analysis.pure)

executable = EXE(
    python_archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="MeetingTranscriber",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(repository_root / "packaging" / "meeting-transcriber.ico"),
    version=str(repository_root / "packaging" / "windows-version.txt"),
)

bundle = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Meeting Transcriber",
)
