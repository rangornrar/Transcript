from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from transcript_v13 import bundle
from transcript_v13.config import AppConfig
from transcript_v13.paths import resolve_paths


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    return path


class BundleTests(unittest.TestCase):
    def test_nothing_bundled_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.assertIsNone(bundle.bundled_ffmpeg_dir(root))
            self.assertIsNone(bundle.bundled_pyannote_dir(root))
            self.assertIsNone(bundle.notices_path(root))
            with mock.patch.dict(os.environ, {"PATH": "x"}):
                self.assertIsNone(bundle.activate_bundled_tools(root))
                self.assertEqual(os.environ["PATH"], "x")

    def test_bundled_ffmpeg_goes_first_in_path_once(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
            _touch(root / "ffmpeg" / name)
            with mock.patch.dict(os.environ, {"PATH": "existing"}, clear=False), mock.patch.object(
                bundle, "_DLL_HANDLES", [object()]
            ):
                directory = bundle.activate_bundled_tools(root)
                bundle.activate_bundled_tools(root)
                entries = os.environ["PATH"].split(os.pathsep)
                self.assertEqual(entries[0], str(directory))
                self.assertEqual(entries.count(str(directory)), 1)
                self.assertIn("existing", entries)

    def test_resource_root_override(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            self.assertEqual(bundle.resource_root({"TRANSCRIPT_RESOURCES": raw}), Path(raw).resolve())

    def test_pyannote_prefers_user_download_then_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as raw_home, tempfile.TemporaryDirectory() as raw_bundle:
            paths = resolve_paths({"TRANSCRIPTPRO_HOME": raw_home})
            config = AppConfig()
            user_dir = paths.models_dir / "pyannote" / "speaker-diarization-community-1"
            with mock.patch.dict(os.environ, {"TRANSCRIPT_RESOURCES": raw_bundle}):
                self.assertEqual(config.pyannote_dir(paths), user_dir)
                _touch(Path(raw_bundle) / bundle.PYANNOTE_SUBDIR / "config.yaml")
                self.assertEqual(config.pyannote_dir(paths), Path(raw_bundle).resolve() / bundle.PYANNOTE_SUBDIR)
                _touch(user_dir / "config.yaml")
                self.assertEqual(config.pyannote_dir(paths), user_dir)


if __name__ == "__main__":
    unittest.main()
