from pathlib import Path
import math
import shutil
import struct
import wave
import pytest
from transcription_app.config.settings import SettingsStore, normalize_engine
from transcription_app.domain.models import Segment, WordToken
from transcription_app.domain.segments import (
    collapse_repetition_cascades,
    find_repetition_cascades,
    merge_channel_segments,
    merge_segments,
    merge_speakers,
    rename_speaker,
)
from transcription_app.infrastructure.export import export_segments, safe_stem, timestamp
from transcription_app.infrastructure.audio import AudioPreprocessor
from transcription_app.infrastructure.quality import profile_for
from transcription_app.infrastructure.refinement import TranscriptRefiner
from transcription_app.infrastructure.transcription import WhisperEngine


def test_timestamp_and_safe_stem():
    assert timestamp(1.25) == "00:00:01,250"
    assert safe_stem(Path("réunion: équipe?.wav")) == "réunion_ équipe_"


def test_merge_removes_boundary_duplicate():
    chunks = [[Segment(0, 2, "Bonjour")], [Segment(1.8, 3, "Bonjour"), Segment(3, 4, "Suite")]]
    assert [s.text for s in merge_segments(chunks)] == ["Bonjour", "Suite"]


def test_merge_removes_partial_boundary_overlap():
    chunks = [
        [Segment(0, 4, "Nous allons maintenant valider le projet")],
        [Segment(3.5, 7, "valider le projet avec toute l'équipe")],
    ]

    merged = merge_segments(chunks, overlap=1.5)

    assert [segment.text for segment in merged] == [
        "Nous allons maintenant valider le projet",
        "avec toute l'équipe",
    ]


def test_speaker_rename():
    segments = [Segment(0, 1, "a", "SPEAKER_00"), Segment(1, 2, "b", "SPEAKER_01")]
    assert rename_speaker(segments, "SPEAKER_00", "Alice") == 1
    assert segments[0].speaker == "Alice"
    assert segments[0].speaker_id == "SPEAKER_00"
    assert segments[0].manually_edited is True


def test_speaker_merge_changes_the_stable_identity():
    segments = [
        Segment(0, 1, "a", "Alice", "SPEAKER_00"),
        Segment(1, 2, "b", "SPEAKER_01", "SPEAKER_01"),
    ]

    assert merge_speakers(segments, "SPEAKER_01", "SPEAKER_00", "Alice") == 2
    assert {segment.speaker_id for segment in segments} == {"SPEAKER_00"}
    assert {segment.speaker for segment in segments} == {"Alice"}


def test_quality_score_flags_silence_and_repetition():
    score, reasons = WhisperEngine._quality_score(
        text="test test test test test test test test",
        start=0.0,
        end=1.0,
        avg_logprob=-1.2,
        no_speech_prob=0.8,
        compression_ratio=3.0,
    )

    assert score < 0.68
    assert "parole détectée avec incertitude" in reasons
    assert "répétitions anormales" in reasons


def test_quality_profile_builds_contextual_prompt():
    profile = profile_for(
        "Precision",
        ["ASIN", "FBA"],
        "Réunion Amazon Seller Central",
        ["Alice", "Karim"],
    )

    assert "Réunion Amazon Seller Central" in (profile.prompt or "")
    assert "Alice, Karim" in (profile.prompt or "")
    assert "ASIN, FBA" in (profile.prompt or "")
    assert profile.chunk_seconds == 300
    assert profile.condition_on_previous_text is True
    assert profile.temperature == (0.0, 0.2, 0.4, 0.6, 0.8)


def test_engine_model_compatibility_rejects_mismatched_explicit_engines():
    assert WhisperEngine("transformers").available_for("large-v3")[0] is False
    assert WhisperEngine("faster-whisper").available_for("parakeet-tdt-0.6b-v3")[0] is False


def test_transformers_engine_preference_is_normalized():
    assert normalize_engine("Transformers") == "transformers"


def test_openai_whisper_does_not_externally_chunk_long_audio(monkeypatch, tmp_path):
    engine = WhisperEngine("openai-whisper")
    source = tmp_path / "long.wav"
    source.write_bytes(b"audio")
    profile = profile_for("Precision")
    monkeypatch.setattr(engine, "_duration_seconds", lambda _source: 3600.0)
    monkeypatch.setattr(engine, "_transcribe_single", lambda *args: [])
    monkeypatch.setattr(engine, "_transcribe_chunked", lambda *args: pytest.fail("unexpected chunking"))

    assert engine.transcribe(source, "fr", "large-v3", lambda _value: None, lambda: False, profile) == []


def test_long_repetition_cascade_is_replaced_by_one_review_marker():
    repeated = [
        Segment(index * 2.0, (index + 1) * 2.0, "La même phrase automatique.") for index in range(8)
    ]

    cleaned, cascades = collapse_repetition_cascades(repeated)

    assert len(cascades) == 1
    assert len(cleaned) == 1
    assert cleaned[0].uncertain is True
    assert "8 segments" in cleaned[0].text
    assert cleaned[0].alternatives == ["La même phrase automatique."]


def test_short_human_repetition_is_not_treated_as_a_cascade():
    repeated = [Segment(index * 0.4, (index + 1) * 0.4, "Oui.") for index in range(4)]

    assert find_repetition_cascades(repeated) == []


def test_v10_audio_filter_preserves_the_original_timeline():
    from transcript_pro_v9_5 import TranscriptionEngine as LegacyEngine

    analysis = {
        "rms_db": -32.0,
        "leading_silence_seconds": 5.0,
        "trailing_silence_seconds": 5.0,
    }
    regular_filter, _ = LegacyEngine.build_audio_enhancement_filter(analysis, "Auto (prudent)")
    safe_filter, settings = LegacyEngine.build_audio_enhancement_filter(
        analysis,
        "Auto (prudent)",
        preserve_timeline=True,
    )

    assert "silenceremove" in regular_filter
    assert "silenceremove" not in safe_filter
    assert settings["trim_enabled"] is True


def test_channel_merge_removes_bleed_but_keeps_simultaneous_speech():
    first = [
        Segment(0.0, 1.0, "Bonjour à tous", confidence=0.9),
        Segment(2.0, 3.0, "Question différente", confidence=0.8),
    ]
    second = [
        Segment(0.02, 1.02, "Bonjour à tous", confidence=0.7),
        Segment(2.1, 3.1, "Réponse simultanée", confidence=0.85),
    ]

    merged = merge_channel_segments([first, second])

    assert [segment.text for segment in merged].count("Bonjour à tous") == 1
    assert "Question différente" in [segment.text for segment in merged]
    assert "Réponse simultanée" in [segment.text for segment in merged]


def test_refiner_prefers_a_more_confident_audio_hypothesis():
    original = Segment(0, 1, "amazone", confidence=0.48, uncertain=True)
    candidate = Segment(0, 1, "Amazon", confidence=0.84)

    assert TranscriptRefiner._prefer_candidate(original, candidate, ["Amazon"]) is True


def test_distinct_stereo_channels_are_prepared_separately(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg requis")
    source = tmp_path / "stereo.wav"
    sample_rate = 16000
    with wave.open(str(source), "wb") as audio:
        audio.setnchannels(2)
        audio.setsampwidth(2)
        audio.setframerate(sample_rate)
        frames = bytearray()
        for index in range(sample_rate * 2):
            left = int(12000 * math.sin(2 * math.pi * 440 * index / sample_rate))
            right = int(10000 * math.sin(2 * math.pi * 733 * index / sample_rate))
            frames.extend(struct.pack("<hh", left, right))
        audio.writeframes(frames)

    paths, diagnostics, cleanup = AudioPreprocessor._prepare_distinct_channels(
        source, False, lambda _message: None
    )

    assert len(paths) == 2
    assert diagnostics["channels_distinct"] is True
    assert all(path.exists() for path in paths)
    shutil.rmtree(cleanup)


def test_exports_are_utf8_and_do_not_overwrite(tmp_path):
    src = tmp_path / "réunion.wav"
    src.touch()
    segments = [Segment(0, 1.2, "Bonjour", "Alice")]
    first = export_segments(segments, src, tmp_path, "srt")
    second = export_segments(segments, src, tmp_path, "srt")
    assert first.read_text(encoding="utf-8").startswith("1\n") and second != first


def test_json_export_serializes_word_timestamps_and_uncertainty(tmp_path):
    src = tmp_path / "réunion.wav"
    src.touch()
    segment = Segment(
        0,
        1,
        "Bonjour",
        confidence=0.55,
        uncertain=True,
        words=[WordToken(0, 1, "Bonjour", 0.55)],
    )

    exported = export_segments([segment], src, tmp_path, "json")
    content = exported.read_text(encoding="utf-8")

    assert '"uncertain": true' in content
    assert '"probability": 0.55' in content


def test_json_export_converts_numpy_boolean_scalars(tmp_path):
    np = __import__("numpy")
    segment = Segment(0.0, 1.0, "Bonjour")
    segment.uncertain = np.bool_(True)

    path = export_segments([segment], tmp_path / "meeting.wav", tmp_path, "json")

    assert '"uncertain": true' in path.read_text(encoding="utf-8")


def test_markdown_and_report_exports_are_distinct(tmp_path):
    src = tmp_path / "meeting.wav"
    src.touch()
    segments = [Segment(0, 1, "On décide de valider le plan.", "Alice")]
    markdown = export_segments(segments, src, tmp_path, "md")
    report = export_segments(segments, src, tmp_path, "report")
    assert markdown.suffix == ".md" and report.name.endswith("__compte-rendu.md")
    assert "Décisions candidates" in report.read_text(encoding="utf-8")


def test_settings_migrate_v9(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        '{"model_size":"turbo","use_diarization":true,"language":"fr"}', encoding="utf-8"
    )
    loaded = SettingsStore(path).load()
    assert loaded.model == "turbo" and loaded.diarization is True and loaded.language == "fr"


def test_legacy_whisper_engine_keeps_openai_whisper_backend():
    assert normalize_engine("whisper") == "openai-whisper"
    assert normalize_engine("Faster-Whisper (rapide)") == "faster-whisper"
    assert normalize_engine("OpenAI Whisper local") == "openai-whisper"
    assert WhisperEngine("whisper").engine_kind == "openai-whisper"
    assert WhisperEngine("openai-whisper").engine_kind == "openai-whisper"


def test_settings_store_migrates_legacy_whisper_to_openai_backend(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"engine":"whisper","model":"large-v3"}', encoding="utf-8")

    loaded = SettingsStore(path).load()

    assert loaded.engine == "openai-whisper"
    assert loaded.model == "large-v3"
