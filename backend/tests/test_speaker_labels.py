"""Merging a timed transcript with speaker turns into a labelled transcript (pure domain logic)."""
from backend.src.domain.speakers import SpeakerTurn, TimedText, label_speakers


def T(start, end, text):
    return TimedText(start, end, text)


def S(start, end, speaker):
    return SpeakerTurn(start, end, speaker)


def test_each_segment_goes_to_the_speaker_it_overlaps_most():
    text = label_speakers(
        [T(0, 4, "Hola a todos."), T(4, 8, "Buenas.")],
        [S(0, 4.5, "SPEAKER_01"), S(4.5, 8, "SPEAKER_00")],
    )
    assert text == "Hablante 1: Hola a todos.\nHablante 2: Buenas."


def test_speakers_are_numbered_by_first_appearance_not_by_raw_id():
    text = label_speakers([T(0, 2, "a"), T(2, 4, "b")], [S(0, 2, "SPEAKER_07"), S(2, 4, "SPEAKER_02")])
    assert text.splitlines() == ["Hablante 1: a", "Hablante 2: b"]


def test_consecutive_segments_of_the_same_speaker_are_joined():
    text = label_speakers([T(0, 2, "uno"), T(2, 4, "dos"), T(4, 6, "tres")], [S(0, 4, "A"), S(4, 6, "B")])
    assert text == "Hablante 1: uno dos\nHablante 2: tres"


def test_a_segment_in_a_gap_takes_the_nearest_speaker():
    text = label_speakers([T(0, 2, "a"), T(5, 6, "b")], [S(0, 2, "A"), S(8, 10, "B")])
    assert text.splitlines() == ["Hablante 1: a", "Hablante 2: b"]


def test_empty_segments_are_skipped_and_no_turns_means_no_labelling():
    assert label_speakers([T(0, 1, "  ")], [S(0, 1, "A")]) == ""
    assert label_speakers([T(0, 1, "hola")], []) is None
    assert label_speakers([], [S(0, 1, "A")]) is None
