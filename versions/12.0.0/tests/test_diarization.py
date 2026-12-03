from __future__ import annotations

from pathlib import Path
import unittest

from transcript_v12.domain.models import Segment, WordToken
from transcript_v12.infrastructure.diarization import (
    DiarizationUnavailable,
    SpeakerProfile,
    SpeakerWindow,
    align_speakers,
    cosine_similarity,
    dependency_diagnostics,
    match_profile,
)


class DiarizationPureTests(unittest.TestCase):
    def test_dependency_diagnostic_lists_each_missing_package(self) -> None:
        missing = dependency_diagnostics(lambda _name: None)
        self.assertEqual(len(missing), 3)
        self.assertTrue(any("resemblyzer" in item for item in missing))
        self.assertTrue(any("scikit-learn" in item for item in missing))

    def test_profile_matching_requires_threshold_and_clear_margin(self) -> None:
        alice = SpeakerProfile("alice", "Alice", (1.0, 0.0))
        clone = SpeakerProfile("clone", "Clone", (0.999, 0.01))
        bob = SpeakerProfile("bob", "Bob", (0.0, 1.0))
        self.assertEqual(match_profile((1.0, 0.0), (alice, bob)).profile.name, "Alice")
        self.assertIsNone(match_profile((1.0, 0.0), (alice, clone), minimum_margin=0.05))
        self.assertIsNone(match_profile((0.7, 0.7), (alice, bob), threshold=0.9))
        self.assertAlmostEqual(cosine_similarity((1, 0), (1, 0)), 1.0)

    def test_alignment_uses_word_votes_and_does_not_mutate_segments(self) -> None:
        original = Segment(
            0.0,
            4.0,
            "bonjour puis réponse",
            words=(
                WordToken(0.0, 0.8, "bonjour"),
                WordToken(2.0, 2.8, "puis"),
                WordToken(2.9, 3.8, "réponse"),
            ),
        )
        windows = (
            SpeakerWindow(0.0, 1.0, "SPEAKER_01"),
            SpeakerWindow(1.5, 4.0, "SPEAKER_02"),
        )
        result = align_speakers((original,), windows, speaker_names={"SPEAKER_02": "Bob"})
        self.assertEqual(result[0].speaker_id, "SPEAKER_02")
        self.assertEqual(result[0].speaker_name, "Bob")
        self.assertIsNone(original.speaker_id)
        self.assertIsNot(result[0], original)

    def test_alignment_falls_back_to_segment_overlap(self) -> None:
        segment = Segment(0.0, 5.0, "texte")
        result = align_speakers(
            (segment,),
            (
                SpeakerWindow(0.0, 1.0, "A"),
                SpeakerWindow(1.0, 5.0, "B"),
            ),
        )
        self.assertEqual(result[0].speaker_id, "B")


if __name__ == "__main__":
    unittest.main()

