from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest


SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from transcript_v13.domain.models import FLAG_LOOP, FLAG_SECOND_PASS, Segment, WordToken
from transcript_v13.infrastructure.diarization import (
    DiarizationRequest,
    SpeakerProfileStore,
    cosine,
)
from transcript_v13.infrastructure.speaker_alignment import (
    SpeakerTurn,
    align,
    collect_words,
    renumber_speakers,
)


def words(*items: tuple[float, float, str]) -> tuple[WordToken, ...]:
    return tuple(WordToken(start, end, text, 0.9) for start, end, text in items)


def segment(*items: tuple[float, float, str], flags: tuple[str, ...] = ()) -> Segment:
    tokens = words(*items)
    return Segment(
        tokens[0].start,
        tokens[-1].end,
        "".join(token.text for token in tokens).strip(),
        words=tokens,
        flags=flags,
    )


class FragmentTests(unittest.TestCase):
    def test_apostrophe_and_hyphen_fragments_are_glued(self) -> None:
        collected = collect_words(
            [
                segment(
                    (0.0, 0.2, " C"),
                    (0.2, 0.2, "'est"),
                    (0.3, 0.5, " là"),
                    (0.5, 0.5, "-bas."),
                    (0.6, 0.8, " Aujourd'"),
                    (0.8, 0.9, "hui"),
                )
            ]
        )
        self.assertEqual([word.clean for word in collected], ["C'est", "là-bas.", "Aujourd'hui"])

    def test_segment_without_words_gets_synthetic_words(self) -> None:
        result = align([Segment(0.0, 2.0, "un deux trois quatre")], ())
        self.assertEqual(result[0].text, "un deux trois quatre")
        self.assertEqual(len(result[0].words), 4)


class AlignmentTests(unittest.TestCase):
    def test_no_word_is_left_without_speaker(self) -> None:
        source = [
            segment((0.0, 0.4, " Bonjour"), (0.4, 0.4, " à"), (0.5, 0.9, " tous.")),
            segment((5.0, 5.4, " Merci"), (5.4, 5.9, " beaucoup.")),
        ]
        turns = [SpeakerTurn(0.1, 0.8, "A"), SpeakerTurn(5.2, 5.8, "B")]
        result = align(source, turns)
        self.assertTrue(all(item.speaker_id for item in result))
        self.assertEqual([item.speaker_id for item in result], ["A", "B"])

    def test_mid_sentence_flicker_is_absorbed(self) -> None:
        source = [
            segment(
                (0.0, 0.3, " Je"),
                (0.3, 0.6, " ne"),
                (0.6, 0.9, " sais"),
                (0.9, 1.1, " pas"),
                (1.1, 1.4, " ce"),
                (1.4, 1.7, " qu'il"),
                (1.7, 2.0, " peut"),
                (2.0, 2.4, " faire."),
            )
        ]
        turns = [
            SpeakerTurn(0.0, 0.9, "A"),
            SpeakerTurn(0.9, 1.1, "B"),
            SpeakerTurn(1.1, 2.5, "A"),
        ]
        result = align(source, turns)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].speaker_id, "A")
        self.assertEqual(result[0].text, "Je ne sais pas ce qu'il peut faire.")

    def test_short_real_reply_is_kept(self) -> None:
        source = [
            segment((0.0, 0.4, " Tu"), (0.4, 0.6, " viens"), (0.6, 1.0, " demain ?")),
            segment((1.6, 1.9, " Oui.")),
            segment((2.5, 2.8, " Parfait,"), (2.8, 3.1, " à"), (3.1, 3.5, " demain.")),
        ]
        turns = [
            SpeakerTurn(0.0, 1.1, "A"),
            SpeakerTurn(1.5, 2.0, "B"),
            SpeakerTurn(2.4, 3.6, "A"),
        ]
        result = align(source, turns)
        self.assertEqual([item.speaker_id for item in result], ["A", "B", "A"])
        self.assertEqual(result[1].text, "Oui.")

    def test_speaker_change_inside_whisper_segment_splits_on_word_boundary(self) -> None:
        source = [
            segment(
                (0.0, 0.4, " On"),
                (0.4, 0.8, " mange"),
                (0.8, 1.2, " ensemble ?"),
                (1.3, 1.7, " Ouais,"),
                (1.7, 2.0, " bonne"),
                (2.0, 2.4, " idée,"),
                (2.4, 2.8, " allons-y."),
            )
        ]
        turns = [SpeakerTurn(0.0, 1.25, "A"), SpeakerTurn(1.25, 3.0, "B")]
        result = align(source, turns)
        self.assertEqual([item.speaker_id for item in result], ["A", "B"])
        self.assertEqual(result[0].text, "On mange ensemble ?")
        self.assertEqual(result[1].text, "Ouais, bonne idée, allons-y.")

    def test_zero_duration_words_still_match_a_turn(self) -> None:
        source = [segment((10.0, 10.0, " ok"), (10.0, 10.0, " d'accord."))]
        result = align(source, [SpeakerTurn(9.9, 10.1, "B")])
        self.assertEqual(result[0].speaker_id, "B")

    def test_long_pause_starts_a_new_paragraph(self) -> None:
        source = [segment((0.0, 0.5, " Premier.")), segment((3.0, 3.5, " Second."))]
        result = align(source, [SpeakerTurn(0.0, 4.0, "A")])
        self.assertEqual(len(result), 2)

    def test_review_flags_follow_rebuilt_segments(self) -> None:
        source = [
            segment((0.0, 0.5, " Texte"), (0.5, 1.0, " répété."), flags=(FLAG_LOOP,)),
            segment((5.0, 5.5, " Propre."), flags=(FLAG_SECOND_PASS,)),
        ]
        result = align(source, [SpeakerTurn(0.0, 6.0, "A")])
        self.assertTrue(result[0].needs_review)
        self.assertFalse(result[1].needs_review)

    def test_renumbering_orders_by_speaking_time(self) -> None:
        source = [
            Segment(0.0, 1.0, "court", speaker_id="X"),
            Segment(2.0, 10.0, "long", speaker_id="Y"),
        ]
        renamed, mapping = renumber_speakers(source)
        self.assertEqual(mapping, {"Y": "SPK01", "X": "SPK02"})
        self.assertEqual(renamed[1].speaker_id, "SPK01")

    def test_alignment_scales_to_one_hour(self) -> None:
        import time

        items = []
        turns = []
        for index in range(12_000):
            start = index * 0.3
            items.append((start, start + 0.25, f" mot{index}" + ("." if index % 12 == 11 else "")))
        for index in range(600):
            turns.append(SpeakerTurn(index * 6.0, index * 6.0 + 5.8, "A" if index % 2 else "B"))
        source = [segment(*items[i : i + 12]) for i in range(0, len(items), 12)]
        started = time.monotonic()
        result = align(source, turns)
        self.assertLess(time.monotonic() - started, 5.0)
        self.assertTrue(all(item.speaker_id in {"A", "B"} for item in result))


class ProfileTests(unittest.TestCase):
    def test_profiles_match_without_duplicates_and_respect_margin(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            store = SpeakerProfileStore(Path(raw) / "profiles.json")
            store.enroll("Hélène", "pyannote", (1.0, 0.0, 0.0))
            store.enroll("Patrick", "pyannote", (0.0, 1.0, 0.0))
            mapping = store.match(
                {"S0": (0.9, 0.1, 0.0), "S1": (0.88, 0.12, 0.0), "S2": (0.0, 0.0, 1.0)},
                "pyannote",
            )
            self.assertEqual(mapping, {"S0": "Hélène"})
            self.assertEqual(store.match({"S0": (1.0, 0.0, 0.0)}, "classique"), {})

    def test_enrollment_averages_embeddings(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            store = SpeakerProfileStore(Path(raw) / "profiles.json")
            store.enroll("A", "pyannote", (1.0, 0.0))
            store.enroll("A", "pyannote", (0.0, 1.0))
            entry = store.load()["A"]["pyannote"]
            self.assertEqual(entry["count"], 2)
            self.assertAlmostEqual(cosine(entry["embedding"], (1.0, 1.0)), 1.0, places=5)


class RequestTests(unittest.TestCase):
    def test_exact_count_wins_over_bounds(self) -> None:
        self.assertEqual(DiarizationRequest(3, 2, 5).pyannote_kwargs(), {"num_speakers": 3})
        self.assertEqual(
            DiarizationRequest(None, 2, 5).pyannote_kwargs(),
            {"min_speakers": 2, "max_speakers": 5},
        )
        self.assertEqual(DiarizationRequest().pyannote_kwargs(), {})


if __name__ == "__main__":
    unittest.main()


class AvailabilityTests(unittest.TestCase):
    def test_missing_pyannote_or_model_is_reported_not_raised(self) -> None:
        from transcript_v13.infrastructure.diarization import PyannoteDiarizer

        with tempfile.TemporaryDirectory() as raw:
            ok, reason = PyannoteDiarizer(Path(raw)).available()
            self.assertFalse(ok)
            self.assertTrue(reason)
