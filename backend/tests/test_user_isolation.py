"""Each authenticated user must only reach their own data (C2)."""
import importlib

import pytest
from fastapi.testclient import TestClient

from backend.src.web.auth.session import create_session_token

SECRET = "s" * 32


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("UPLOADS_TEMP_DIR", str(tmp_path / "chunks"))
    from backend.src.runner import web
    return importlib.reload(web).app


def client_for(app, email):
    client = TestClient(app)
    client.cookies.set("session", create_session_token({"sub": email, "email": email, "username": email}, SECRET))
    return client


@pytest.fixture
def ana(app):
    return client_for(app, "ana@example.com")


@pytest.fixture
def bob(app):
    return client_for(app, "bob@example.com")


@pytest.fixture
def ana_job(ana):
    resp = ana.post("/api/transcriptions", json={
        "job_id": "job-ana", "audio_filename": "ana.mp3", "mode": "resumen",
        "transcription_text": "secreto de ana", "summary_output": "resumen de ana",
    })
    assert resp.status_code == 200
    return "job-ana"


def test_list_only_returns_own_transcriptions(ana, bob, ana_job):
    assert [t["job_id"] for t in ana.get("/api/transcriptions").json()] == [ana_job]
    assert bob.get("/api/transcriptions").json() == []


def test_get_other_users_transcription_is_404(bob, ana_job):
    assert bob.get(f"/api/transcriptions/{ana_job}").status_code == 404


def test_owner_can_read_own_transcription(ana, ana_job):
    assert ana.get(f"/api/transcriptions/{ana_job}").json()["transcription_text"] == "secreto de ana"


def test_rename_other_users_transcription_is_404_and_unchanged(ana, bob, ana_job):
    assert bob.patch(f"/api/transcriptions/{ana_job}", json={"audio_filename": "hack.mp3"}).status_code == 404
    assert ana.get(f"/api/transcriptions/{ana_job}").json()["audio_filename"] == "ana.mp3"


def test_delete_other_users_transcription_is_404_and_kept(ana, bob, ana_job):
    assert bob.delete(f"/api/transcriptions/{ana_job}").status_code == 404
    assert ana.get(f"/api/transcriptions/{ana_job}").status_code == 200


def test_conversations_of_other_user_are_not_readable_or_writable(ana, bob, ana_job):
    assert ana.post("/api/conversations", json={"job_id": ana_job, "role": "user", "content": "hola"}).status_code == 200
    assert bob.get(f"/api/conversations/{ana_job}").status_code == 404
    assert bob.post("/api/conversations", json={"job_id": ana_job, "role": "user", "content": "x"}).status_code == 404
    assert len(ana.get(f"/api/conversations/{ana_job}").json()) == 1


def test_status_does_not_leak_other_users_content(bob, ana_job):
    body = bob.get(f"/api/status/{ana_job}").json()
    assert body.get("transcription") is None and body.get("summary") is None


def test_save_cannot_overwrite_other_users_job(ana, bob, ana_job):
    resp = bob.post("/api/transcriptions", json={
        "job_id": ana_job, "audio_filename": "x.mp3", "mode": "resumen",
        "transcription_text": "pisado", "summary_output": "pisado",
    })
    assert resp.status_code == 404
    assert ana.get(f"/api/transcriptions/{ana_job}").json()["transcription_text"] == "secreto de ana"
