from backend.src.domain.transcript_import import parse_transcript

TEAMS_VTT = """WEBVTT

00:00:01.000 --> 00:00:04.000
<v Juan Pérez>Hola a todos.</v>

00:00:04.500 --> 00:00:07.000
<v Juan Pérez>Empezamos con el refinamiento.</v>

00:00:08.000 --> 00:00:10.000
<v Ana Ruiz>Perfecto, yo tengo dos tareas.</v>
"""

ZOOM_VTT = """WEBVTT

1
00:00:05.000 --> 00:00:08.000
Juan Pérez: Buenos días.

2
00:00:09.000 --> 00:00:11.000
Ana Ruiz: Buenos días, ¿empezamos?
"""

SRT = """1
00:00:01,000 --> 00:00:03,000
Primera línea

2
00:00:03,500 --> 00:00:05,000
segunda línea
"""


def test_teams_vtt_keeps_real_speaker_names_and_merges_consecutive_turns():
    result = parse_transcript(TEAMS_VTT, "reunion.vtt")
    assert result.text == (
        "Juan Pérez: Hola a todos. Empezamos con el refinamiento.\n"
        "Ana Ruiz: Perfecto, yo tengo dos tareas."
    )
    assert result.speakers == ["Juan Pérez", "Ana Ruiz"]


def test_zoom_vtt_with_cue_numbers_and_inline_names():
    result = parse_transcript(ZOOM_VTT, "zoom.vtt")
    assert result.text == "Juan Pérez: Buenos días.\nAna Ruiz: Buenos días, ¿empezamos?"
    assert result.speakers == ["Juan Pérez", "Ana Ruiz"]


def test_srt_without_speakers_becomes_continuous_text():
    result = parse_transcript(SRT, "sub.srt")
    assert result.text == "Primera línea segunda línea"
    assert result.speakers == []


def test_plain_text_is_returned_unchanged_apart_from_trimming():
    result = parse_transcript("  Hola\nmundo  \n", "notas.txt")
    assert result.text == "Hola\nmundo"
    assert result.speakers == []


def test_timestamp_text_inside_a_plain_file_is_not_treated_as_a_cue():
    result = parse_transcript("Nos vemos a las 10:30 --> mañana", "notas.txt")
    assert result.text == "Nos vemos a las 10:30 --> mañana"


def test_empty_input_gives_empty_result():
    result = parse_transcript("WEBVTT\n\n", "vacio.vtt")
    assert result.text == ""
    assert result.speakers == []
