"""The real API app must reject forged cookies (C1)."""
import importlib

import pytest
from fastapi.testclient import TestClient

from backend.src.web.auth.session import create_session_token

SECRET = "s" * 32


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("UPLOADS_TEMP_DIR", str(tmp_path / "chunks"))
    from backend.src.runner import web
    web = importlib.reload(web)
    return TestClient(web.app)


def test_api_rejects_forged_logged_in_cookie(api):
    resp = api.get("/api/transcriptions", cookies={"logged_in": "true"})
    assert resp.status_code == 401


def test_api_accepts_valid_session(api):
    token = create_session_token({"sub": "1", "email": "a@b.c", "username": "a"}, SECRET)
    resp = api.get("/api/transcriptions", cookies={"session": token})
    assert resp.status_code == 200


def preflight(api, origin):
    return api.options(
        "/api/transcriptions",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )


def test_cors_does_not_allow_arbitrary_origins_by_default(api):
    resp = preflight(api, "https://evil.example")
    assert "access-control-allow-origin" not in resp.headers


def test_cors_allows_only_configured_origins(monkeypatch, tmp_path):
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://app.example, https://other.example")
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("UPLOADS_TEMP_DIR", str(tmp_path / "chunks"))
    from backend.src.runner import web
    client = TestClient(importlib.reload(web).app)
    ok = preflight(client, "https://app.example")
    assert ok.headers["access-control-allow-origin"] == "https://app.example"
    assert "access-control-allow-origin" not in preflight(client, "https://evil.example").headers
