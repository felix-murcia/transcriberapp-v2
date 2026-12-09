"""HTTP contract of POST /api/retry-summary/{job_id}."""
import importlib

import pytest
from fastapi.testclient import TestClient

from backend.src.web.auth.session import create_session_token

SECRET = "s" * 32
OWNER = "a@b.c"


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/t.db")
    from backend.src.runner import web
    web = importlib.reload(web)
    client = TestClient(web.app)
    client.cookies.set("session", create_session_token({"sub": "1", "email": OWNER}, SECRET))
    retries = []
    monkeypatch.setattr(web, "retry_summary_job", lambda **kw: retries.append(kw))
    return client, web, retries


def failed_job(web, job_id="j1", transcription="texto"):
    history = web.get_history_service().history
    history.start_job(OWNER, job_id=job_id, audio_filename="charla", mode="resumen", email=None)
    history.fail_job(job_id, "402", transcription_text=transcription)


def test_retry_restarts_the_job_and_schedules_the_summary(env):
    client, web, retries = env
    failed_job(web)

    response = client.post("/api/retry-summary/j1")

    assert response.status_code == 200
    assert response.json() == {"success": True, "status": "processing", "job_id": "j1"}
    assert [r["job_id"] for r in retries] == ["j1"]
    assert client.get("/api/status/j1").json()["status"] == "processing"


def test_retry_of_unknown_job_is_404(env):
    client, _, retries = env
    assert client.post("/api/retry-summary/nope").status_code == 404
    assert retries == []


def test_retry_without_a_stored_transcription_is_400(env):
    client, web, retries = env
    failed_job(web, transcription=None)
    assert client.post("/api/retry-summary/j1").status_code == 400
    assert retries == []


# --- POST /api/retry-audio/{job_id}: reprocess the audio that is still stored ---
def test_retry_audio_restarts_the_job_and_schedules_reprocessing(env, monkeypatch):
    client, web, _ = env
    runs = []
    monkeypatch.setattr(web, "retry_audio_job", lambda **kw: runs.append(kw))
    failed_job(web, transcription=None)
    web.LocalAudioLibrary("audios").save("charla", ".mp3", b"x")

    response = client.post("/api/retry-audio/j1")

    assert response.status_code == 200
    assert response.json() == {"success": True, "status": "processing", "job_id": "j1"}
    assert [r["job_id"] for r in runs] == ["j1"]


def test_retry_audio_without_the_stored_audio_is_a_400_with_a_clear_message(env, monkeypatch):
    client, web, _ = env
    monkeypatch.setattr(web, "retry_audio_job", lambda **kw: None)
    failed_job(web, transcription=None)

    response = client.post("/api/retry-audio/j1")

    assert response.status_code == 400
    assert "audio" in response.json()["detail"]
