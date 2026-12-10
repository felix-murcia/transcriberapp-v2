"""Endpoints validate their JSON with Pydantic models (B3)."""
import importlib

import pytest
from fastapi.testclient import TestClient

from backend.src.web.auth.session import create_session_token

SECRET = "s" * 32


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("UPLOADS_TEMP_DIR", str(tmp_path / "c"))
    from backend.src.runner import web
    c = TestClient(importlib.reload(web).app)
    c.cookies.set("session", create_session_token({"sub": "1", "email": "a@a.c", "username": "a"}, SECRET))
    return c


def test_conversation_missing_fields_is_422_not_500(client):
    assert client.post("/api/conversations", json={"job_id": "x"}).status_code == 422


def test_conversation_wrong_types_is_422(client):
    assert client.post("/api/conversations", json={"job_id": "x", "role": "user", "content": {"a": 1}}).status_code == 422


def test_conversation_unknown_transcription_is_404(client):
    r = client.post("/api/conversations", json={"job_id": "nope", "role": "user", "content": "hola"})
    assert r.status_code == 404


def test_save_transcription_rejects_non_string_fields(client):
    assert client.post("/api/transcriptions", json={"audio_filename": ["x"]}).status_code == 422


def test_rename_requires_string_and_keeps_400_for_blank(client):
    assert client.patch("/api/transcriptions/j", json={"audio_filename": 5}).status_code == 422
    assert client.patch("/api/transcriptions/j", json={"audio_filename": "  "}).status_code == 400


def test_chat_blank_message_is_still_400(client):
    assert client.post("/api/chat/stream", json={"job_id": "j", "message": ""}).status_code == 400


def test_process_text_blank_is_still_400(client):
    assert client.post("/api/process-text", json={"text": " "}).status_code == 400


def test_openapi_documents_payload_schemas(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert {"ConversationMessageIn", "SaveTranscriptionIn", "RenameTranscriptionIn", "ChatStreamIn", "ProcessTextIn"} <= set(schemas)
