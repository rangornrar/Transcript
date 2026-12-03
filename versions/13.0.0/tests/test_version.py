"""La version affichée, celle du paquet et celle de l'installateur ont une seule source."""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def _pyproject_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    return re.search(r'^version = "([^"]+)"', text, re.MULTILINE).group(1)


def test_package_version_comes_from_pyproject():
    from transcript_v13 import __version__

    assert __version__ == _pyproject_version()


def test_no_hardcoded_version_left_in_sources():
    pattern = re.compile(r"\b1[23]\.\d+\.\d+\b")
    offenders = []
    for path in (ROOT / "src").rglob("*.py"):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line) and "version" in line.lower():
                offenders.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    installer = (ROOT / "packaging" / "transcript_v13.iss").read_text(encoding="utf-8")
    assert re.search(r'#define AppVersion "1[23]\.', installer) is None
    assert not offenders, offenders


def test_window_shows_the_version():
    from PySide6.QtWidgets import QApplication, QLabel

    from transcript_v13 import __version__
    from transcript_v13.presentation import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    try:
        texts = [label.text() for label in window.findChildren(QLabel)]
        assert f"Version {__version__}" in texts
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()
