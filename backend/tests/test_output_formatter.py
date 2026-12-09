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


def test_summary_and_metrics_files_are_named_after_the_job_id_and_mode(tmp_path):
    formatter = LocalOutputFormatter(str(tmp_path))

    md = formatter.save_output(JOB_ID, "Reunión.mp3", "# R", "resumen")
    js = formatter.save_metrics(JOB_ID, "Reunión.mp3", "# R", "resumen")

    assert Path(md) == tmp_path / "outputs" / f"{JOB_ID}-resumen.md"
    assert (tmp_path / "outputs" / "metrics" / f"{JOB_ID}-resumen.json").exists()
    assert js["job_id"] == JOB_ID


def test_two_jobs_with_the_same_audio_name_do_not_overwrite_each_other(tmp_path):
    formatter = LocalOutputFormatter(str(tmp_path))
    first = formatter.save_output("job-a", "charla.mp3", "uno", "resumen")
    second = formatter.save_output("job-b", "charla.mp3", "dos", "resumen")

    assert first != second
    assert Path(first).read_text(encoding="utf-8") == "uno"


def test_modes_of_the_same_job_get_their_own_file(tmp_path):
    formatter = LocalOutputFormatter(str(tmp_path))
    a = formatter.save_output(JOB_ID, "a.mp3", "x", "resumen")
    b = formatter.save_output(JOB_ID, "a.mp3", "y", "tecnico")

    assert Path(a).name == f"{JOB_ID}-resumen.md" and Path(b).name == f"{JOB_ID}-tecnico.md"
