"""LocalOutputFormatter: the transcription file is named after the job id."""
from pathlib import Path

from backend.src.infrastructure.output import LocalOutputFormatter

JOB_ID = "6866f1f6-3761-4a72-aa37-6646d46774f8"


def test_transcription_file_is_named_after_the_job_id(tmp_path):
    path = LocalOutputFormatter(str(tmp_path)).save_transcription(
        JOB_ID, "spring boot _ kafka course [gpx7smdUkgU].mp3", "hola"
    )

    assert Path(path) == tmp_path / "transcripts" / f"{JOB_ID}.txt"
    assert Path(path).read_text(encoding="utf-8") == "hola"


def test_job_id_cannot_escape_the_transcripts_directory(tmp_path):
    path = LocalOutputFormatter(str(tmp_path)).save_transcription("../../etc/passwd", "a.mp3", "x")

    assert Path(path).parent == tmp_path / "transcripts"
