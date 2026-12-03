from __future__ import annotations

import unittest

from transcript_v13.application.errors import explain_error


class ErrorExplanationTests(unittest.TestCase):
    CASES = {
        "cuda-dll": "[WinError 127] La procédure spécifiée est introuvable. Error loading "
        "\"cudnn_engines_precompiled64_9.dll\" or one of its dependencies.",
        "vram": "CUDA out of memory. Tried to allocate 1.20 GiB",
        "cuda": "RuntimeError: CUDA error: unspecified launch failure",
        "ffmpeg": "[WinError 2] Le fichier spécifié est introuvable: 'ffmpeg'",
        "unreadable": "D:/a.m4a: Invalid data found when processing input",
        "model": "Modèle introuvable : medium.pt",
        "missing-file": "[Errno 2] No such file or directory: 'E:/audio/réunion.mp3'",
        "disk": "OSError: [Errno 28] No space left on device",
        "permission": "PermissionError: [Errno 13] Permission denied: 'C:/out/a.docx'",
        "worker": "worker is not running",
    }

    def test_known_errors_are_explained_in_plain_french(self) -> None:
        for code, error in self.CASES.items():
            with self.subTest(code=code):
                explanation = explain_error(error)
                self.assertEqual(explanation.code, code)
                self.assertTrue(explanation.action)
                self.assertIn(error, explanation.technical)

    def test_traceback_is_used_and_kept(self) -> None:
        explanation = explain_error("boom", "Traceback ...\ntorch.OutOfMemoryError: CUDA out of memory")
        self.assertEqual(explanation.code, "vram")
        self.assertIn("Traceback", explanation.as_text())

    def test_unknown_error_keeps_first_line(self) -> None:
        explanation = explain_error("ValueError: étrange\nligne 2")
        self.assertEqual(explanation.code, "unknown")
        self.assertEqual(explanation.message, "ValueError: étrange")


if __name__ == "__main__":
    unittest.main()
