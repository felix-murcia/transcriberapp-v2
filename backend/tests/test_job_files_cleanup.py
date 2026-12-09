"""Borrar un trabajo del historial borra todos sus ficheros (y solo los suyos)."""
import importlib
import logging

import pytest
from fastapi.testclient import TestClient

from backend.src.application.history import TranscriptionHistoryService
from backend.src.domain.exceptions import JobNotFoundError
from backend.src.infrastructure.storage.job_files import LocalJobFiles
from backend.src.web.auth.session import create_session_token

JOB = "6866f1f6-3761-4a72-aa37-6646d46774f8"
OTHER = "aaaaaaaa-3761-4a72-aa37-6646d46774f8"


def touch(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def layout(root):
    return [root / "audios", root / "transcripts", root / "outputs", root / "outputs" / "metrics", root / "tmp"]


def test_adapter_removes_every_file_of_the_job_and_nothing_else(tmp_path):
    audios, transcripts, outputs, metrics, tmp = layout(tmp_path)
    mine = [
        touch(audios / f"{JOB}.mp3"), touch(transcripts / f"{JOB}.txt"),
        touch(outputs / f"{JOB}-resumen.md"), touch(outputs / f"{JOB}-tecnico.md"),
        touch(metrics / f"{JOB}-resumen.json"),
        touch(tmp / f"{JOB}-groq-abc" / f"{JOB}-chunk-000.mp3"),
    ]
    others = [touch(audios / f"{OTHER}.mp3"), touch(outputs / f"{OTHER}-resumen.md"), touch(transcripts / "notas.txt")]

    removed = LocalJobFiles(layout(tmp_path)).delete_job_files(JOB)

    assert removed == 6
    assert not any(p.exists() for p in mine)
    assert all(p.exists() for p in others)
    assert not (tmp / f"{JOB}-groq-abc").exists()


def test_adapter_ignores_missing_directories_and_unsafe_ids(tmp_path):
    adapter = LocalJobFiles(layout(tmp_path))
    assert adapter.delete_job_files(JOB) == 0
    keep = touch(tmp_path / "audios" / "x.mp3")
    assert adapter.delete_job_files("../..") == 0 and adapter.delete_job_files("") == 0
    assert keep.exists()


class FakeHistory:
    def __init__(self, owns=True):
        self.owns = owns

    def delete(self, owner, job_id):
        return self.owns


class FakeFiles:
    def __init__(self, raises=False):
        self.deleted, self.raises = [], raises

    def delete_job_files(self, job_id):
        if self.raises:
            raise OSError("busy")
        self.deleted.append(job_id)
        return 1


def test_deleting_a_job_deletes_its_files():
    files = FakeFiles()
    TranscriptionHistoryService(FakeHistory(), files).delete("ana", JOB)
    assert files.deleted == [JOB]


def test_files_are_untouched_when_the_job_is_not_the_owners():
    files = FakeFiles()
    with pytest.raises(JobNotFoundError):
        TranscriptionHistoryService(FakeHistory(owns=False), files).delete("bob", JOB)
    assert files.deleted == []


def test_a_file_cleanup_failure_does_not_undo_the_deletion(caplog):
    with caplog.at_level(logging.ERROR):
        TranscriptionHistoryService(FakeHistory(), FakeFiles(raises=True)).delete("ana", JOB)
    assert "ficheros" in caplog.text


def test_http_delete_removes_the_files_of_the_job(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SESSION_SECRET", "s" * 32)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("APP_BASE_DIR", str(tmp_path / "app"))
    from backend.src.runner import web
    web = importlib.reload(web)
    client = TestClient(web.app)
    client.cookies.set("session", create_session_token({"sub": "1", "email": "a@b.c"}, "s" * 32))
    web.get_history_service().history.start_job("a@b.c", job_id=JOB, audio_filename="charla", mode="resumen", email=None)
    audio = touch(tmp_path / "audios" / f"{JOB}.mp3")
    summary = touch(tmp_path / "app" / "outputs" / f"{JOB}-resumen.md")

    assert client.delete(f"/api/transcriptions/{JOB}").status_code == 200

    assert not audio.exists() and not summary.exists()
