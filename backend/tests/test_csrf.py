"""CSRF defence in depth: unsafe requests must come from the app's own origin."""
import importlib

import pytest
from fastapi.testclient import TestClient

from backend.src.web.auth.session import create_session_token

SECRET = "s" * 32


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("UPLOADS_TEMP_DIR", str(tmp_path / "chunks"))
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    from backend.src.runner import web
    web = importlib.reload(web)
    c = TestClient(web.app, base_url="http://app.example.com")
    c.cookies.set("session", create_session_token({"sub": "1", "email": "a@b.c", "username": "a"}, SECRET))
    return c


def post(client, **headers):
    return client.post("/api/upload-cancel", data={"uploadId": "nope"}, headers=headers)


def test_cross_site_origin_is_rejected(client):
    assert post(client, Origin="https://evil.example").status_code == 403


def test_same_origin_is_allowed(client):
    assert post(client, Origin="http://app.example.com").status_code == 200  # reaches the handler


def test_referer_is_checked_when_origin_is_missing(client):
    assert post(client, Referer="https://evil.example/page").status_code == 403
    assert post(client, Referer="http://app.example.com/page").status_code == 200


def test_requests_without_origin_or_referer_are_allowed(client):
    assert post(client).status_code == 200


def test_null_origin_is_rejected(client):
    assert post(client, Origin="null").status_code == 403


def test_safe_methods_are_never_blocked(client):
    assert client.get("/health", headers={"Origin": "https://evil.example"}).status_code == 200


def test_logout_is_protected_too(client):
    assert client.post("/api/auth/logout", headers={"Origin": "https://evil.example"}).status_code == 403


def test_cors_allowed_origins_env_adds_trusted_origins(client, monkeypatch):
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://front.example, https://other.example")
    assert post(client, Origin="https://front.example").status_code == 200
    assert post(client, Origin="https://evil.example").status_code == 403
