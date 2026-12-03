from __future__ import annotations

from pathlib import Path
import math
import shutil
import struct
import sys
import tempfile
import unittest
import wave


SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import numpy as np

from transcript_v13.domain.models import FLAG_LOOP
from transcript_v13.infrastructure.asr import ASRSegment, ASRSettings, DummyEngine, WindowTranscript
from transcript_v13.infrastructure.decoding import DecodingProfile, profile_for
from transcript_v13.infrastructure.diarization import DiarizationOutput
from transcript_v13.infrastructure.pipeline import PipelineRequest, TranscriptionPipeline
from transcript_v13.infrastructure.speaker_alignment import SpeakerTurn
from transcript_v13.infrastructure.text_quality import (
    find_repetition,
    is_known_hallucination,
    looks_like_loop,
)
from transcript_v13.infrastructure.vad import SpeechRegion, energy_speech_regions, pack_windows


class TextQualityTests(unittest.TestCase):
    def test_oral_tics_are_not_loops(self) -> None:
        self.assertFalse(looks_like_loop("C'est, c'est, c'est. Non, mais c'est que le souci, c'est lui."))
        self.assertFalse(looks_like_loop("Ouais, ouais, ouais. Bah, moi, à part ça."))

    def test_real_loops_are_detected(self) -> None:
        self.assertTrue(looks_like_loop("Merci beaucoup. " * 12))
        repetition = find_repetition(("on va voir " * 6).split())
        self.assertIsNotNone(repetition)
        self.assertEqual(repetition.ngram, 3)

    def test_known_hallucinations(self) -> None:
        self.assertTrue(is_known_hallucination("Sous-titrage ST' 501"))
        self.assertTrue(is_known_hallucination(" Merci d'avoir regardé cette vidéo !"))
        self.assertFalse(is_known_hallucination("Merci d'avoir regardé le dossier hier."))


class WindowTests(unittest.TestCase):
    def test_windows_never_exceed_limit_and_split_on_long_silence(self) -> None:
        regions = [SpeechRegion(0, 10), SpeechRegion(11, 20), SpeechRegion(20.5, 27), SpeechRegion(40, 75)]
        windows = pack_windows(regions, max_seconds=28.0, max_gap=2.0)
        self.assertTrue(all(window.duration <= 28.0 + 1e-6 for window in windows))
        self.assertEqual(windows[0].start, 0)
        self.assertEqual(windows[0].end, 27)
        self.assertEqual(windows[1].start, 40)
        self.assertAlmostEqual(sum(w.duration for w in windows[1:]), 35.0)

    def test_energy_vad_finds_tone_bursts(self) -> None:
        rate = 16_000
        silence = np.zeros(rate * 2, dtype=np.float32)
        tone = (0.3 * np.sin(2 * math.pi * 220 * np.arange(rate) / rate)).astype(np.float32)
        audio = np.concatenate([silence, tone, silence, tone, silence])
        regions = energy_speech_regions(audio)
        self.assertEqual(len(regions), 2)
        self.assertAlmostEqual(regions[0].start, 1.75, delta=0.1)


class ProfileTests(unittest.TestCase):
    def test_prudent_profile_never_conditions_on_previous_text(self) -> None:
        profile = profile_for("Precision")
        self.assertEqual(profile.name, "prudent")
        self.assertFalse(profile.condition_on_previous_text)
        self.assertGreaterEqual(profile.beam_size, 5)
        self.assertLessEqual(profile.window_seconds, 30)

    def test_prompt_contains_vocabulary_and_participants_only(self) -> None:
        profile = DecodingProfile().with_context(vocabulary=["Nexus", "HLDD"], participants=["Hélène"])
        self.assertIn("Nexus", profile.prompt)
        self.assertIn("Hélène", profile.prompt)
        self.assertIsNone(DecodingProfile().prompt)


def _write_wav(path: Path, seconds: float) -> None:
    rate = 16_000
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        frames = bytearray()
        for index in range(int(seconds * rate)):
            t = index / rate
            # Deux « voix » séparées par un silence de 3 s.
            active = (0.5 < t < 6.0) or (9.0 < t < 14.0)
            value = int(9000 * math.sin(2 * math.pi * (180 if t < 7 else 260) * t)) if active else 0
            frames += struct.pack("<h", value)
        handle.writeframes(bytes(frames))


class _LoopingEngine(DummyEngine):
    """Boucle à la première tentative, correct ensuite."""

    def __init__(self) -> None:
        super().__init__(ASRSettings(backend="dummy", dummy_text="Bonjour à tous, on commence."))
        self.calls = 0

    def transcribe_window(self, audio, *, offset, language, profile, cancelled):  # noqa: ANN001
        self.calls += 1
        if self.calls == 1:
            text = "Sous-titrage ST' 501"
            hallucination = ASRSegment(offset, offset + 1, text, ())
            loop_words = tuple(
                {"start": offset + i * 0.1, "end": offset + i * 0.1 + 0.1, "word": " merci", "probability": 0.4}
                for i in range(20)
            )
            loop = ASRSegment(offset + 1, offset + 3, " ".join(["merci"] * 20), loop_words)
            return WindowTranscript((hallucination, loop), -1.2, 0.2, 0.0)
        return super().transcribe_window(audio, offset=offset, language=language, profile=profile, cancelled=cancelled)


class _FakeDiarizer:
    name = "pyannote"

    def available(self):  # noqa: ANN201
        return True, "prêt"

    def unload(self) -> None:
        return None

    def run(self, waveform, request, *, progress, cancelled):  # noqa: ANN001, ANN201
        progress(1.0)
        return DiarizationOutput(
            (SpeakerTurn(0.0, 7.0, "spk_a"), SpeakerTurn(8.5, 15.0, "spk_b")),
            "pyannote",
            "cpu",
            {"spk_a": (1.0, 0.0), "spk_b": (0.0, 1.0)},
        )


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg requis")
class PipelineTests(unittest.TestCase):
    def test_end_to_end_with_retry_hallucination_removal_and_speakers(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "réunion.wav"
            _write_wav(source, 15.0)
            engine = _LoopingEngine()
            pipeline = TranscriptionPipeline(
                engine,
                backend="dummy",
                device="cpu",
                workspace=root / "tmp",
                pyannote_dir=root / "pyannote",
            )
            pipeline._diarizers["pyannote"] = _FakeDiarizer()
            stages = []
            result = pipeline.run(
                PipelineRequest(source=source, language="fr", diarization=True),
                progress=lambda stage, value, detail: stages.append((stage, value)),
            )
            metadata = result["metadata"]
            self.assertEqual(metadata["windows"], 2)
            self.assertEqual(metadata["retried_windows"], 1)
            self.assertEqual(metadata["hallucinations_removed"], 1)
            texts = " ".join(item["text"] for item in result["final_segments"])
            self.assertNotIn("Sous-titrage", texts)
            self.assertNotIn("merci merci", texts)
            speakers = {item["speaker_name"] for item in result["final_segments"]}
            self.assertEqual(speakers, {"Intervenant 1", "Intervenant 2"})
            self.assertEqual(set(result["speakers"]), {"SPK01", "SPK02"})
            values = [value for _stage, value in stages]
            self.assertEqual(values, sorted(values))
            self.assertFalse(any((root / "tmp").glob("chunks-*")))

    def test_persistent_loop_is_collapsed_not_deleted(self) -> None:
        class AlwaysLoop(DummyEngine):
            def __init__(self) -> None:
                super().__init__(ASRSettings(backend="dummy"))

            def transcribe_window(self, audio, *, offset, language, profile, cancelled):  # noqa: ANN001
                tokens = ["Il", "faut", "voir."] + ["on", "verra"] * 10
                words = tuple(
                    {"start": offset + i * 0.2, "end": offset + i * 0.2 + 0.2, "word": " " + w, "probability": 0.5}
                    for i, w in enumerate(tokens)
                )
                return WindowTranscript((ASRSegment(offset, offset + 5, " ".join(tokens), words),), -0.8, 0.1, 0.0)

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "boucle.wav"
            _write_wav(source, 7.0)
            pipeline = TranscriptionPipeline(
                AlwaysLoop(), backend="dummy", device="cpu", workspace=root / "tmp", pyannote_dir=root / "p"
            )
            result = pipeline.run(PipelineRequest(source=source, language="fr", diarization=False, profile="rapide"))
            segment = result["final_segments"][0]
            self.assertTrue(segment["text"].startswith("Il faut voir. on verra on verra"))
            self.assertLess(segment["text"].count("verra"), 4)
            self.assertIn(FLAG_LOOP, segment["flags"])


if __name__ == "__main__":
    unittest.main()


class MetricsTests(unittest.TestCase):
    def test_word_error_rate(self) -> None:
        from transcript_v13.infrastructure.metrics import word_errors

        result = word_errors("Bonjour à tous, on commence.", "bonjour a tous on commence la")
        self.assertEqual(result.reference_words, 5)
        self.assertEqual((result.substitutions, result.deletions, result.insertions), (1, 0, 1))
        self.assertAlmostEqual(result.wer, 0.4)

    def test_der_with_relabelled_speakers(self) -> None:
        from transcript_v13.infrastructure.metrics import diarization_errors

        reference = [(0.0, 10.0, "Hélène"), (10.0, 20.0, "Patrick")]
        perfect = diarization_errors(reference, [(0.0, 10.0, "SPK02"), (10.0, 20.0, "SPK01")])
        self.assertAlmostEqual(perfect.der, 0.0, places=3)
        self.assertEqual(perfect.mapping, {"SPK01": "Patrick", "SPK02": "Hélène"})
        collapsed = diarization_errors(reference, [(0.0, 20.0, "SPK01")])
        self.assertAlmostEqual(collapsed.confusion, 0.5, delta=0.03)


class _BrokenDiarizer(_FakeDiarizer):
    def run(self, waveform, request, *, progress, cancelled):  # noqa: ANN001, ANN201
        raise RuntimeError("[WinError 127] cudnn_engines_precompiled64_9.dll")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg requis")
class CheckpointTests(unittest.TestCase):
    """Sprint 2 : plus aucune transcription perdue à cause de la séparation des voix."""

    def _pipeline(self, root: Path, diarizer) -> TranscriptionPipeline:  # noqa: ANN001
        pipeline = TranscriptionPipeline(
            DummyEngine(ASRSettings(backend="dummy", dummy_text="Bonjour à tous, on commence.")),
            backend="dummy",
            device="cpu",
            workspace=root / "tmp",
            pyannote_dir=root / "pyannote",
        )
        pipeline._diarizers["pyannote"] = diarizer
        pipeline._diarizers["classique"] = diarizer
        return pipeline

    def test_raw_transcript_is_checkpointed_before_speaker_separation(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "a.wav"
            _write_wav(source, 15.0)
            order = []
            pipeline = self._pipeline(root, _FakeDiarizer())
            original = pipeline._diarize

            def spy(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
                order.append("diarization")
                return original(*args, **kwargs)

            pipeline._diarize = spy
            result = pipeline.run(
                PipelineRequest(source=source, language="fr", diarization=True),
                checkpoint=lambda partial: order.append(("checkpoint", len(partial["raw_segments"]), partial["metadata"]["partial"])),
            )
            self.assertEqual(order[0][0], "checkpoint")
            self.assertGreater(order[0][1], 0)
            self.assertTrue(order[0][2])
            self.assertEqual(order[1], "diarization")
            self.assertTrue(result["speakers"])

    def test_speaker_separation_failure_keeps_the_transcript(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "a.wav"
            _write_wav(source, 15.0)
            result = self._pipeline(root, _BrokenDiarizer()).run(
                PipelineRequest(source=source, language="fr", diarization=True)
            )
            self.assertTrue(result["final_segments"])
            self.assertEqual(result["speakers"], {})
            self.assertIn("WinError 127", result["metadata"]["diarization_error"])
            self.assertTrue(any("Relancer la séparation des voix" in w for w in result["metadata"]["warnings"]))

    def test_rediarize_reuses_the_saved_transcript(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "a.wav"
            _write_wav(source, 15.0)
            first = self._pipeline(root, _BrokenDiarizer()).run(PipelineRequest(source=source, language="fr", diarization=True))
            from transcript_v13.domain.models import Segment

            raw_segments = [Segment.from_dict(item) for item in first["raw_segments"]]
            engine_calls = []
            pipeline = self._pipeline(root, _FakeDiarizer())
            pipeline.engine.transcribe_window = lambda *a, **k: engine_calls.append(1)  # type: ignore[method-assign]
            second = pipeline.rediarize(
                PipelineRequest(source=source, language="fr", diarization=True, num_speakers=2),
                raw_segments,
                metadata=first["metadata"],
            )
            self.assertEqual(engine_calls, [])
            self.assertEqual(set(second["speakers"]), {"SPK01", "SPK02"})
            self.assertNotIn("diarization_error", second["metadata"])
            self.assertFalse(any("voix" in w for w in second["metadata"]["warnings"]))
            self.assertEqual(second["raw_segments"], first["raw_segments"])

    def test_rediarize_failure_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "a.wav"
            _write_wav(source, 7.0)
            from transcript_v13.domain.models import Segment

            with self.assertRaises(RuntimeError):
                self._pipeline(root, _BrokenDiarizer()).rediarize(
                    PipelineRequest(source=source, language="fr", diarization=True),
                    [Segment(1.0, 2.0, "Bonjour.")],
                )
