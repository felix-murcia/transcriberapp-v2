"""HTTP contract of /api/process-audio with typed results (A6)."""
import importlib

import pytest
from fastapi.testclient import TestClient

from backend.src.domain.entities import ProcessingResult
from backend.src.web.auth.session import create_session_token

SECRET = "s" * 32


class Processor:
    def __init__(self, outcome):
        self.outcome = outcome

    def execute(self, **kw):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture
def call(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("UPLOADS_TEMP_DIR", str(tmp_path / "c"))
    from backend.src.runner import web
    web = importlib.reload(web)
    client = TestClient(web.app)
    client.cookies.set("session", create_session_token({"sub": "1", "email": "a@b.c"}, SECRET))

    def run(outcome):
        monkeypatch.setattr(web, "ProcessAudioUseCase", lambda service: Processor(outcome))
        return client.post("/api/process-audio", data={"mode": "resumen"}, files={"file": ("a.mp3", b"abc")})
    return run


def test_success_body(call):
    body = call(ProcessingResult("j", "a", "resumen", "T", "S", success=True)).json()
    assert (body["success"], body["transcription"], body["summary"], body["error"]) == (True, "T", "S", None)


def test_validation_failure_is_200_with_error_type(call):
    resp = call(ProcessingResult("j", "a", "resumen", success=False, error="bad", error_type="validation_error"))
    assert resp.status_code == 200
    assert resp.json()["success"] is False and resp.json()["error_type"] == "validation_error"


def test_unexpected_error_is_500_with_json_error(call):
    resp = call(RuntimeError("kaput"))
    assert resp.status_code == 500
    assert resp.json()["success"] is False and resp.json()["error"] == "kaput"
