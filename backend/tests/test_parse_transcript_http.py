"""HTTP contract of POST /api/parse-transcript."""
import importlib

import pytest
from fastapi.testclient import TestClient

from backend.src.web.auth.session import create_session_token

SECRET = "s" * 32

VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n<v Ana Ruiz>Hola.</v>\n"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/t.db")
    from backend.src.runner import web
    web = importlib.reload(web)
    c = TestClient(web.app)
    c.cookies.set("session", create_session_token({"sub": "1", "email": "a@b.c"}, SECRET))
    return c


def test_returns_clean_text_and_speakers(client):
    response = client.post("/api/parse-transcript", json={"filename": "r.vtt", "content": VTT})

    assert response.status_code == 200
    assert response.json() == {"text": "Ana Ruiz: Hola.", "speakers": ["Ana Ruiz"]}


def test_empty_transcript_is_400(client):
    response = client.post("/api/parse-transcript", json={"filename": "r.vtt", "content": "WEBVTT\n"})

    assert response.status_code == 400


def test_requires_login(client):
    client.cookies.clear()

    response = client.post("/api/parse-transcript", json={"filename": "r.vtt", "content": VTT})

    assert response.status_code == 401
