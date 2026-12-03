from __future__ import annotations

from pathlib import Path
import struct
import tempfile
import unittest
import warnings
import wave

from transcript_v12.domain.models import Segment, WordToken
from transcript_v12.infrastructure.diarization import (
    DiarizationConfig,
    DiarizationUnavailable,
    LocalSpeakerDiarizer,
    SpeakerProfile,
    SpeakerWindow,
    _choose_cluster_count,
    _cluster,
    align_speakers,
    build_speaker_turns,
    cosine_similarity,
    dependency_diagnostics,
    merge_speaker_turns,
    match_profile,
    post_process_speaker_turns,
    read_pcm16_wav,
    smooth_speaker_windows,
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

    def test_alignment_splits_a_whisper_segment_at_word_boundaries(self) -> None:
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
        self.assertEqual(len(result), 2)
        self.assertEqual([item.speaker_id for item in result], ["SPEAKER_01", "SPEAKER_02"])
        self.assertEqual(result[1].speaker_name, "Bob")
        self.assertEqual((result[0].start, result[0].end), (0.0, 0.8))
        self.assertEqual((result[1].start, result[1].end), (2.0, 3.8))
        self.assertIsNone(original.speaker_id)
        self.assertIsNot(result[0], original)

    def test_word_split_loses_and_duplicates_no_word(self) -> None:
        words = tuple(
            WordToken(index, index + 0.4, text, 0.9)
            for index, text in enumerate(("Un", "deux", "trois", "quatre"))
        )
        result = align_speakers(
            (Segment(0.0, 3.4, "Un deux trois quatre", words=words),),
            (
                SpeakerWindow(0.0, 1.5, "A"),
                SpeakerWindow(1.5, 2.5, "B"),
                SpeakerWindow(2.5, 4.0, "A"),
            ),
        )
        flattened = tuple(word for segment in result for word in segment.words)
        self.assertEqual(flattened, words)
        self.assertEqual([item.speaker_id for item in result], ["A", "B", "A"])
        self.assertTrue(all(left.end <= right.start for left, right in zip(result, result[1:])))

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

    def test_post_processing_does_not_erase_a_short_confirmed_reply(self) -> None:
        segments = (
            Segment(0.0, 2.0, "Je pense que", speaker_id="A"),
            Segment(2.1, 2.8, "nous devrions", speaker_id="B"),
            Segment(2.9, 5.0, "commencer demain.", speaker_id="A"),
        )
        result = post_process_speaker_turns(segments)
        self.assertEqual([item.speaker_id for item in result], ["A", "B", "A"])

    def test_clear_silence_preserves_a_short_real_reply(self) -> None:
        segments = (
            Segment(0.0, 3.0, "Est-ce que cela vous convient ?", speaker_id="A"),
            Segment(4.0, 4.6, "Oui.", speaker_id="B"),
        )
        result = post_process_speaker_turns(segments)
        self.assertEqual([item.speaker_id for item in result], ["A", "B"])

    def test_sustained_new_speaker_is_confirmed_and_merged(self) -> None:
        segments = (
            Segment(0.0, 2.0, "Première intervention.", speaker_id="A"),
            Segment(2.1, 3.0, "Je réponds", speaker_id="B"),
            Segment(3.1, 5.0, "avec plusieurs arguments.", speaker_id="B"),
        )
        result = post_process_speaker_turns(segments)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[1].speaker_id, "B")
        self.assertEqual(result[1].text, "Je réponds avec plusieurs arguments.")

    def test_same_speaker_is_not_merged_across_a_long_silence(self) -> None:
        segments = (
            Segment(0.0, 2.0, "Premier paragraphe.", speaker_id="A"),
            Segment(4.0, 6.0, "Reprise après silence.", speaker_id="A"),
        )
        self.assertEqual(len(merge_speaker_turns(segments)), 2)

    def test_isolated_window_label_is_replaced(self) -> None:
        windows = (
            SpeakerWindow(0.0, 1.5, "A"),
            SpeakerWindow(0.75, 2.25, "B"),
            SpeakerWindow(1.5, 3.0, "A"),
        )
        result = smooth_speaker_windows(windows)
        self.assertEqual([item.speaker_id for item in result], ["A", "A", "A"])

    def test_short_reply_is_preserved_when_embedding_confirms_its_voice(self) -> None:
        windows = (
            SpeakerWindow(0.0, 1.5, "A", embedding=(1.0, 0.0)),
            SpeakerWindow(0.25, 1.75, "A", embedding=(0.99, 0.01)),
            SpeakerWindow(0.50, 2.0, "B", embedding=(0.0, 1.0)),
            SpeakerWindow(0.75, 2.25, "A", embedding=(1.0, 0.0)),
            SpeakerWindow(1.0, 2.5, "A", embedding=(0.99, 0.01)),
        )
        result = smooth_speaker_windows(windows)
        self.assertEqual([item.speaker_id for item in result], ["A", "A", "B", "A", "A"])

    def test_silence_separates_two_turns_even_for_the_same_voice(self) -> None:
        turns = build_speaker_turns(
            (
                SpeakerWindow(0.0, 1.5, "A"),
                SpeakerWindow(0.25, 1.75, "A"),
                SpeakerWindow(3.0, 4.5, "A", gap_before=2.5),
            )
        )
        self.assertEqual(len(turns), 2)
        self.assertGreater(turns[1].start - turns[0].end, 0.0)

    def test_native_wav_reader_preserves_silence_without_audio_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "normalized.wav"
            samples = [0] * 16_000 + [1_000] * 16_000
            with wave.open(str(path), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(16_000)
                output.writeframes(b"".join(struct.pack("<h", value) for value in samples))
            with warnings.catch_warnings(record=True) as caught:
                waveform = read_pcm16_wav(path)
            self.assertEqual(len(waveform), 32_000)
            self.assertTrue((waveform[:16_000] == 0).all())
            self.assertFalse(caught)

    def test_window_timestamps_include_audio_chunk_offset(self) -> None:
        import numpy as np

        class FakeEncoder:
            def embed_utterance(self, chunk, **_kwargs):
                size = len(chunk)
                return chunk, np.asarray(((1.0, 0.0), (1.0, 0.0))), (
                    slice(0, min(size, 16_000)),
                    slice(min(size, 4_000), min(size, 20_000)),
                )

        diarizer = LocalSpeakerDiarizer()
        windows, _ = diarizer._embed_windows(
            np.ones(24_000, dtype=np.float32), FakeEncoder(), offset=900.0
        )
        self.assertEqual(windows[0][:2], (900.0, 901.0))

    def test_offsets_remain_correct_across_audio_chunks(self) -> None:
        import numpy as np

        class FakeEncoder:
            def embed_utterance(self, chunk, **_kwargs):
                return chunk, np.asarray(((1.0, 0.0), (1.0, 0.0))), (
                    slice(0, 16_000), slice(4_000, 20_000)
                )

        diarizer = LocalSpeakerDiarizer()
        waveform = np.ones(24_000, dtype=np.float32)
        first, _ = diarizer._embed_windows(waveform, FakeEncoder(), offset=0.0)
        second, _ = diarizer._embed_windows(waveform, FakeEncoder(), offset=900.0)
        self.assertLess(first[-1][1], second[0][0])
        self.assertEqual(second[0][0], 900.0)

    def test_auto_cluster_count_can_return_one_speaker(self) -> None:
        import numpy as np

        matrix = np.tile(np.asarray(((1.0, 0.0),), dtype=np.float32), (10, 1))

        class FakeClustering:
            def __init__(self, n_clusters, **_kwargs):
                self.n_clusters = n_clusters

            def fit_predict(self, values):
                return np.asarray([index % self.n_clusters for index in range(len(values))])

        count = _choose_cluster_count(
            matrix, 1, 8, FakeClustering,
            lambda *_args, **_kwargs: 0.05,
        )
        self.assertEqual(count, 1)

    def test_manual_cluster_count_is_respected(self) -> None:
        import numpy as np

        seen = []

        class FakeClustering:
            def __init__(self, n_clusters, **_kwargs):
                seen.append(n_clusters)
                self.n_clusters = n_clusters

            def fit_predict(self, values):
                return np.asarray([index % self.n_clusters for index in range(len(values))])

        labels = _cluster(np.eye(4, dtype=np.float32), 3, FakeClustering)
        self.assertEqual(seen, [3])
        self.assertEqual(len(set(labels)), 3)

    def test_default_configuration_uses_fine_partial_embeddings(self) -> None:
        config = DiarizationConfig()
        self.assertEqual(config.embedding_rate, 4.0)
        self.assertEqual(config.analysis_chunk_seconds, 300.0)


if __name__ == "__main__":
    unittest.main()
