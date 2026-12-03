# -*- mode: python ; coding: utf-8 -*-
# Spécification PyInstaller de Transcript V13 — mode « dossier » (onedir).
#
# Le mode dossier est volontaire : Qt/PySide6 (LGPL v3) et FFmpeg (LGPL) restent
# des DLL séparées, remplaçables par l'utilisateur, ce qu'exige la LGPL.
# Ne pas passer en exécutable unique (--onefile).
#
# Lancement : scripts\build_v13.ps1 (prépare FFmpeg, le modèle pyannote et les licences).

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, copy_metadata

ROOT = Path(SPECPATH).resolve().parent

datas = []
binaries = []
hiddenimports = []

# Paquets qui chargent des fichiers de données ou des sous-modules dynamiquement.
for package in (
    "pyannote.audio",
    "pyannote.core",
    "pyannote.pipeline",
    "pyannote.database",
    "pyannote.metrics",
    "faster_whisper",
    "ctranslate2",
    "whisper",
    "torchcodec",
    "asteroid_filterbanks",
    "lightning_fabric",
    "pytorch_lightning",
    "speechbrain",
):
    try:
        package_datas, package_binaries, package_hidden = collect_all(package)
    except Exception:
        continue
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

datas += collect_data_files("resemblyzer")
datas += collect_data_files("reportlab")
datas += collect_data_files("docx")
# Source unique de la version (lue par transcript_v13.__init__ une fois figé).
datas.append((str(ROOT / "pyproject.toml"), "."))

# Bibliothèques qui lisent leur propre version via importlib.metadata.
for distribution in (
    "torch",
    "torchaudio",
    "lightning",
    "pytorch-lightning",
    "torchmetrics",
    "pyannote.audio",
    "pyannote.core",
    "pyannote.pipeline",
    "huggingface_hub",
    "safetensors",
    "numpy",
    "tqdm",
    "regex",
    "requests",
    "packaging",
    "filelock",
    "openai-whisper",
    "faster-whisper",
    "ctranslate2",
    "torchcodec",
):
    try:
        datas += copy_metadata(distribution)
    except Exception:
        pass

# Ressources préparées par build_v13.ps1 (absentes = simplement ignorées).
for folder, target in (
    ("vendor/ffmpeg", "ffmpeg"),
    ("models/pyannote", "models/pyannote"),
    ("licenses", "licenses"),
):
    source = ROOT / folder
    if source.is_dir():
        datas.append((str(source), target))
notices = ROOT / "THIRD_PARTY_NOTICES.md"
if notices.is_file():
    datas.append((str(notices), "."))

excludes = [
    # Modules Qt lourds non utilisés par l'application.
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore",
    "PySide6.QtQuick3D",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    # Outils de développement.
    "pytest",
    "ruff",
    "IPython",
    "tkinter",
]

a = Analysis(
    [str(ROOT / "run_v13.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + ["transcript_v13.presentation.licenses_dialog"],
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Transcript",
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "packaging" / "transcript.ico") if (ROOT / "packaging" / "transcript.ico").is_file() else None,
    version=str(ROOT / "packaging" / "version_info.txt") if (ROOT / "packaging" / "version_info.txt").is_file() else None,
    upx=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Transcript",
)
