"""Génère THIRD_PARTY_NOTICES.md et le dossier licenses/ à partir de l'environnement installé.

Usage (depuis la racine de la V13) :

    .venv\\Scripts\\python.exe scripts\\generate_third_party_notices.py
    .venv\\Scripts\\python.exe scripts\\generate_third_party_notices.py --ffmpeg-dir vendor\\ffmpeg

Le script lit les métadonnées des paquets réellement installés (versions exactes),
copie leurs fichiers de licence, ajoute les composants hors pip (modèles, FFmpeg,
bibliothèques NVIDIA) et signale les licences à surveiller (copyleft ou inconnues).
Il ne télécharge rien. À relancer à chaque changement de dépendances, avant un build.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date
import importlib.metadata as metadata
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]

# Outils de développement : jamais livrés avec l'application.
DEV_ONLY = {
    "pip", "setuptools", "wheel", "pytest", "iniconfig", "pluggy", "ruff", "mypy",
    "pyinstaller", "pyinstaller-hooks-contrib", "altgraph", "pefile", "pywin32-ctypes",
    "transcript-v13",
}

LICENSE_FILE_PATTERN = re.compile(r"(licen[cs]e|copying|notice|authors)", re.IGNORECASE)
WATCH_PATTERN = re.compile(r"\b(L?GPL|AGPL|MPL|EPL|CDDL|CC-BY-NC|Commons Clause)\b", re.IGNORECASE)

# Licences connues mais absentes des métadonnées de certains paquets (vérifiées sur leurs dépôts).
KNOWN_LICENSES = {
    "pyannote-audio": "MIT",
    "pyannote-core": "MIT",
    "pyannote-database": "MIT",
    "pyannote-metrics": "MIT",
    "pyannote-pipeline": "MIT",
    "pyannoteai-sdk": "MIT",
    "llvmlite": "BSD-2-Clause",
    "kiwisolver": "BSD-3-Clause",
    "primepy": "MIT",
    "pytorch-metric-learning": "MIT",
    "resemblyzer": "Apache-2.0",
    "tokenizers": "Apache-2.0",
    "safetensors": "Apache-2.0",
}

MANUAL_COMPONENTS = """\
## Composants hors paquets Python

### Modèle de diarisation pyannote `speaker-diarization-community-1`

- Auteurs : Hervé Bredin et l'équipe pyannote.audio / pyannoteAI.
- Source : https://huggingface.co/pyannote/speaker-diarization-community-1
- Licence : Creative Commons Attribution 4.0 International (CC-BY-4.0),
  https://creativecommons.org/licenses/by/4.0/legalcode
- Modifications : aucune. Les poids, `config.yaml` et les sous-modèles
  (segmentation, embedding, PLDA) sont redistribués à l'identique.
- Le pipeline intègre des composants WeSpeaker et VBx, couverts par la même attribution.

### Modèles de transcription Whisper

- OpenAI Whisper (large-v3, large-v3-turbo et variantes), © OpenAI, licence MIT,
  https://github.com/openai/whisper
- Conversions CTranslate2 utilisées par Faster-Whisper, licence MIT :
  `Systran/faster-whisper-large-v3`, `Systran/faster-distil-whisper-large-v3`,
  `dropbox-dash/faster-whisper-large-v3-turbo`.
- Silero VAD (fourni avec faster-whisper), © Silero Team, licence MIT.

### FFmpeg

- Ce logiciel utilise des bibliothèques du projet FFmpeg (https://ffmpeg.org),
  distribuées sous licence GNU LGPL v2.1 ou ultérieure, dans une version compilée
  sans composant GPL.
- FFmpeg est livré sous forme d'exécutables et de DLL séparés, que l'utilisateur
  peut remplacer par sa propre version compatible.
- Le code source exact de la version livrée est disponible sur demande, ou à
  l'adresse indiquée dans `licenses/ffmpeg/`.

### Qt for Python (PySide6) et Qt

- © The Qt Company Ltd. Utilisés selon les termes de la GNU LGPL v3.
- Les bibliothèques Qt et PySide6 sont livrées sous forme de fichiers séparés et
  non modifiés ; elles peuvent être remplacées par une version compatible.
- Code source : https://code.qt.io/cgit/pyside/pyside-setup.git/ et
  https://download.qt.io/official_releases/qt/

### Bibliothèques NVIDIA (CUDA, cuDNN, cuBLAS…)

- Livrées avec PyTorch (index CUDA 12.8), © NVIDIA Corporation, redistribuées selon
  les licences NVIDIA applicables aux bibliothèques redistribuables.
"""


@dataclass
class Package:
    name: str
    version: str
    license: str
    homepage: str
    license_files: list[Path] = field(default_factory=list)

    @property
    def key(self) -> str:
        return normalize(self.name)


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def default_site_packages() -> Path:
    for candidate in (ROOT / ".venv" / "Lib" / "site-packages", ROOT / ".venv" / "lib"):
        if candidate.is_dir():
            if candidate.name == "lib":
                found = sorted(candidate.glob("python3*/site-packages"))
                if found:
                    return found[0]
                continue
            return candidate
    return Path(sys.prefix) / "Lib" / "site-packages"


def license_of(dist: metadata.Distribution) -> str:
    md = dist.metadata
    expression = (md.get("License-Expression") or "").strip()
    if expression:
        return expression
    raw = (md.get("License") or "").strip()
    first_line = raw.splitlines()[0].strip() if raw else ""
    classifiers = [
        value.split("::")[-1].strip()
        for value in (md.get_all("Classifier") or [])
        if value.startswith("License ::") and "OSI Approved" not in value.split("::")[-1]
    ]
    looks_like_text = len(first_line) > 40 or first_line.upper() in {"", "UNKNOWN"} or set(first_line) <= {"="}
    if first_line and not looks_like_text:
        return first_line
    known = KNOWN_LICENSES.get(normalize(md["Name"]))
    if known:
        return known
    if classifiers:
        return " ; ".join(classifiers)
    return first_line[:80] if first_line else "INCONNUE"


def homepage_of(dist: metadata.Distribution) -> str:
    md = dist.metadata
    if md.get("Home-page"):
        return md["Home-page"]
    for value in md.get_all("Project-URL") or []:
        label, _, url = value.partition(",")
        if label.strip().lower() in {"homepage", "source", "repository", "source code", "code"}:
            return url.strip()
    for value in md.get_all("Project-URL") or []:
        return value.partition(",")[2].strip()
    return ""


def collect(site_packages: Path) -> list[Package]:
    packages: dict[str, Package] = {}
    for dist in metadata.distributions(path=[str(site_packages)]):
        name = dist.metadata["Name"]
        if not name or normalize(name) in DEV_ONLY:
            continue
        files = []
        for entry in dist.files or []:
            parts = Path(str(entry)).parts
            in_dist_info = parts and parts[0].endswith((".dist-info", ".egg-info"))
            if in_dist_info and LICENSE_FILE_PATTERN.search(Path(str(entry)).name):
                located = Path(dist.locate_file(entry))
                if located.is_file():
                    files.append(located)
        package = Package(name, dist.version, license_of(dist), homepage_of(dist), files)
        packages.setdefault(package.key, package)
    return sorted(packages.values(), key=lambda item: item.key)


def copy_licenses(packages: list[Package], target: Path, ffmpeg_dir: Path | None) -> None:
    python_dir = target / "python"
    if python_dir.exists():
        # Repart d'un dossier propre ; à défaut (suppression interdite), les fichiers sont écrasés.
        shutil.rmtree(python_dir, ignore_errors=True)
    for package in packages:
        destination = python_dir / f"{package.key}-{package.version}"
        names = [source.name for source in package.license_files]
        for source in package.license_files:
            destination.mkdir(parents=True, exist_ok=True)
            # Nom préfixé par le dossier d'origine seulement si deux fichiers portent le même nom.
            name = source.name if names.count(source.name) == 1 else f"{source.parent.name}-{source.name}"
            shutil.copy2(source, destination / name)
    if ffmpeg_dir:
        ffmpeg_target = target / "ffmpeg"
        ffmpeg_target.mkdir(parents=True, exist_ok=True)
        for source in ffmpeg_dir.rglob("*"):
            if source.is_file() and LICENSE_FILE_PATTERN.search(source.name):
                shutil.copy2(source, ffmpeg_target / source.name)


def render(packages: list[Package]) -> str:
    lines = [
        "# Mentions et licences des composants tiers",
        "",
        "Transcript utilise les composants libres suivants. Leur présence ne modifie pas la",
        "licence de Transcript lui-même. Les textes complets des licences sont dans le dossier",
        "`licenses/` livré avec l'application.",
        "",
        (
            f"*Inventaire généré automatiquement le {date.today().isoformat()} "
            "par `scripts/generate_third_party_notices.py`.*"
        ),
        "",
        MANUAL_COMPONENTS,
        "## Paquets Python",
        "",
        "| Paquet | Version | Licence | Projet |",
        "|---|---|---|---|",
    ]
    for package in packages:
        licence = package.license.replace("|", "/")
        lines.append(f"| {package.name} | {package.version} | {licence} | {package.homepage} |")
    lines.append("")
    return "\n".join(lines)


def watch_list(packages: list[Package]) -> list[Package]:
    return [
        package
        for package in packages
        if WATCH_PATTERN.search(package.license) or package.license == "INCONNUE"
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site-packages", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=ROOT)
    parser.add_argument("--ffmpeg-dir", type=Path, default=None, help="dossier FFmpeg livré (copie de ses licences)")
    args = parser.parse_args(argv)

    site_packages = (args.site_packages or default_site_packages()).resolve()
    if not site_packages.is_dir():
        print(f"site-packages introuvable : {site_packages}", file=sys.stderr)
        return 2
    packages = collect(site_packages)
    output = args.output_dir.resolve()
    copy_licenses(packages, output / "licenses", args.ffmpeg_dir)
    (output / "THIRD_PARTY_NOTICES.md").write_text(render(packages), encoding="utf-8")

    print(f"{len(packages)} paquets inventoriés depuis {site_packages}")
    without_text = [package.name for package in packages if not package.license_files]
    if without_text:
        print("Sans fichier de licence dans le paquet (texte à ajouter à la main) : " + ", ".join(without_text))
    watched = watch_list(packages)
    if watched:
        print("À surveiller (copyleft ou licence inconnue) :")
        for package in watched:
            print(f"  - {package.name} {package.version} : {package.license}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
