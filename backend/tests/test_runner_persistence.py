"""The runner must use the shared persistence configuration (A2)."""
import importlib

import pytest
from fastapi.testclient import TestClient

from backend.src.infrastructure import persistence
from backend.src.infrastructure.persistence.models import Transcription
from backend.src.web.auth.session import create_session_token

SECRET = "s" * 32


@pytest.fixture
def runner(monkeypatch, tmp_path):
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/shared.db")
    monkeypatch.setenv("UPLOADS_TEMP_DIR", str(tmp_path / "chunks"))
    from backend.src.runner import web
    return importlib.reload(web)


def test_runner_uses_the_shared_engine(runner):
    assert runner.engine is persistence.get_engine()


def test_data_saved_through_api_is_visible_through_shared_session(runner):
    client = TestClient(runner.app)
    client.cookies.set("session", create_session_token({"sub": "1", "email": "a@b.c", "username": "a"}, SECRET))
    assert client.post("/api/transcriptions", json={
        "job_id": "j1", "audio_filename": "x.mp3", "mode": "resumen",
        "transcription_text": "t", "summary_output": "s",
    }).status_code == 200
    session = persistence.get_session()
    try:
        assert session.query(Transcription).filter_by(job_id="j1").count() == 1
    finally:
        session.close()
