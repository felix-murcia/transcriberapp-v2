"""HTTP contract of /api/process-audio: accepts the audio and returns a job to poll."""
import importlib

import pytest
from fastapi.testclient import TestClient

from backend.src.web.auth.session import create_session_token

SECRET = "s" * 32


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("UPLOADS_TEMP_DIR", str(tmp_path / "c"))
    from backend.src.runner import web
    web = importlib.reload(web)
    client = TestClient(web.app)
    client.cookies.set("session", create_session_token({"sub": "1", "email": "a@b.c"}, SECRET))
    jobs = []
    monkeypatch.setattr(web, "process_audio_job", lambda **kw: jobs.append(kw))
    return client, jobs, tmp_path


def post(client, name="Charla.mp3", mode="resumen", email=None):
    data = {"mode": mode, **({"email": email} if email else {})}
    return client.post("/api/process-audio", data=data, files={"file": (name, b"abc")})


def test_returns_a_job_to_poll_without_processing_inline(env):
    client, jobs, _ = env
    body = post(client).json()
    assert body["success"] is True and body["status"] == "processing" and body["job_id"]
    assert len(jobs) == 1 and jobs[0]["job_id"] == body["job_id"]


def test_background_job_receives_display_name_mode_email_and_audio_key(env):
    client, jobs, tmp_path = env
    job_id = post(client, name="Mi Charla.mp3", mode="resumen", email="x@y.z").json()["job_id"]
    job = jobs[0]
    assert (job["nombre"], job["modo"], job["email"], job["audio_key"]) == ("Mi Charla", "resumen", "x@y.z", job_id)
    assert (tmp_path / "audios" / f"{job_id}.mp3").read_bytes() == b"abc"


def test_unsupported_format_is_400_and_starts_nothing(env):
    client, jobs, _ = env
    assert post(client, name="a.exe").status_code == 400
    assert jobs == []


def test_the_speaker_option_is_passed_to_the_job_and_is_off_by_default(env):
    client, jobs, _ = env
    post(client)
    client.post("/api/process-audio", data={"mode": "resumen", "identifySpeakers": "true"}, files={"file": ("a.mp3", b"abc")})
    assert [j["identify_speakers"] for j in jobs] == [False, True]
