from transcription_app.domain.models import Segment, WordToken
from transcription_app.infrastructure.diarization import (
    LocalSpeakerDiarizer,
    SpeakerTurn,
    align_segments_to_speaker_turns,
)


def test_word_timestamps_split_segment_at_speaker_change():
    segment = Segment(
        start=0.0,
        end=4.0,
        text="Bonjour comment allez-vous Très bien merci",
        words=[
            WordToken(0.0, 0.8, " Bonjour", 0.95),
            WordToken(0.8, 1.8, " comment", 0.93),
            WordToken(1.8, 2.2, " allez-vous", 0.92),
            WordToken(2.2, 3.0, " Très", 0.96),
            WordToken(3.0, 3.5, " bien", 0.97),
            WordToken(3.5, 4.0, " merci", 0.98),
        ],
    )
    turns = [
        SpeakerTurn(0.0, 2.2, "SPEAKER_00"),
        SpeakerTurn(2.2, 4.0, "SPEAKER_01"),
    ]

    aligned = align_segments_to_speaker_turns([segment], turns)

    assert len(aligned) == 2
    assert aligned[0].speaker_id == "SPEAKER_00"
    assert aligned[0].text == "Bonjour comment allez-vous"
    assert aligned[1].speaker_id == "SPEAKER_01"
    assert aligned[1].text == "Très bien merci"
    assert aligned[1].start == 2.2


def test_segment_without_words_is_not_cut_mid_sentence():
    segment = Segment(0.0, 4.0, "Une phrase complète sans timestamps de mots.")
    turns = [
        SpeakerTurn(0.0, 3.0, "SPEAKER_00"),
        SpeakerTurn(3.0, 4.0, "SPEAKER_01"),
    ]

    aligned = align_segments_to_speaker_turns([segment], turns)

    assert len(aligned) == 1
    assert aligned[0].text == segment.text
    assert aligned[0].speaker_id == "SPEAKER_00"


def test_adjacent_segments_from_same_speaker_are_merged():
    segments = [
        Segment(
            0.0,
            1.0,
            "Bonjour",
            words=[WordToken(0.0, 1.0, "Bonjour")],
        ),
        Segment(
            1.1,
            2.0,
            "à tous.",
            words=[WordToken(1.1, 2.0, " à"), WordToken(1.5, 2.0, " tous.")],
        ),
    ]

    aligned = align_segments_to_speaker_turns(segments, [SpeakerTurn(0.0, 3.0, "SPEAKER_00")])

    assert len(aligned) == 1
    assert aligned[0].text == "Bonjour à tous."


def test_word_outside_speaker_turn_is_left_for_review():
    segment = Segment(
        2.0,
        2.5,
        "Oui",
        words=[WordToken(2.0, 2.5, "Oui", 0.92)],
    )

    aligned = align_segments_to_speaker_turns([segment], [SpeakerTurn(0.0, 1.0, "SPEAKER_00")])

    assert aligned[0].speaker_id is None
    assert aligned[0].speaker_uncertain is True


def test_short_speaker_turn_keeps_identity_but_is_uncertain():
    segment = Segment(
        1.0,
        1.4,
        "Non",
        words=[WordToken(1.0, 1.4, "Non", 0.9)],
    )
    short_turn = SpeakerTurn(
        1.0,
        1.4,
        "SPEAKER_01",
        confidence=0.48,
        uncertain=True,
    )

    aligned = align_segments_to_speaker_turns([segment], [short_turn])

    assert aligned[0].speaker_id == "SPEAKER_01"
    assert aligned[0].speaker_uncertain is True


def test_smoothing_only_removes_a_short_acoustically_false_switch():
    import numpy as np

    labels = np.asarray([0, 0, 1, 0, 0, 1, 1])
    embeddings = np.asarray(
        [
            [1.0, 0.0],
            [0.98, 0.02],
            [0.97, 0.03],
            [1.0, 0.0],
            [0.99, 0.01],
            [0.02, 0.98],
            [0.0, 1.0],
        ],
        dtype=np.float32,
    )
    slices = [slice(index * 25, (index + 1) * 25) for index in range(len(labels))]

    smoothed = LocalSpeakerDiarizer._smooth_labels(
        labels, slices, sample_rate=100, embeddings=embeddings
    )

    assert smoothed.tolist() == [0, 0, 0, 0, 0, 1, 1]


def test_build_turns_does_not_fill_a_long_pause():
    turns = LocalSpeakerDiarizer._build_turns(
        [slice(0, 100), slice(100, 200), slice(1200, 1300)],
        [0, 0, 1],
        sample_rate=100,
    )

    assert turns[0].end == 2.0
    assert turns[1].start == 12.0


def test_known_profiles_stabilize_cluster_names():
    import numpy as np

    embeddings = np.asarray([[1.0, 0.0], [0.9, 0.1], [0.0, 1.0], [0.1, 0.9]], dtype=np.float32)
    names = LocalSpeakerDiarizer._match_profiles(
        embeddings,
        np.asarray([0, 0, 1, 1]),
        {"Alice": [1.0, 0.0], "Bob": [0.0, 1.0]},
    )

    assert names == {0: "Alice", 1: "Bob"}
