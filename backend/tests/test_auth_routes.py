"""Tests for session-based authentication (C1)."""
import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from backend.src.web.auth import routes
from backend.src.web.auth.dependencies import require_user
from backend.src.web.auth.session import create_session_token

SECRET = "s" * 32
USER = {"sub": "42", "email": "ana@example.com", "username": "ana"}


@pytest.fixture(autouse=True)
def session_secret(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", SECRET)


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(routes.router)

    @app.get("/protected")
    def protected(user: dict = Depends(require_user)):
        return user

    return TestClient(app, follow_redirects=False)


def valid_cookie():
    return {"session": create_session_token(USER, SECRET)}


def test_protected_route_rejects_requests_without_session(client):
    assert client.get("/protected").status_code == 401


def test_protected_route_rejects_forged_logged_in_cookie(client):
    resp = client.get("/protected", cookies={"logged_in": "true", "user_id": "1"})
    assert resp.status_code == 401


def test_protected_route_rejects_session_signed_with_other_secret(client):
    forged = create_session_token(USER, "other-secret-" * 3)
    assert client.get("/protected", cookies={"session": forged}).status_code == 401


def test_protected_route_returns_user_for_valid_session(client):
    resp = client.get("/protected", cookies=valid_cookie())
    assert resp.status_code == 200
    assert resp.json()["email"] == "ana@example.com"


def test_protected_route_is_closed_when_secret_is_not_configured(client, monkeypatch):
    cookies = valid_cookie()
    monkeypatch.delenv("SESSION_SECRET")
    assert client.get("/protected", cookies=cookies).status_code == 401


def test_check_auth_ignores_forged_logged_in_cookie(client):
    resp = client.get("/api/auth/check", cookies={"logged_in": "true"})
    assert resp.json() == {"logged_in": False}


def test_check_auth_reports_user_for_valid_session(client):
    body = client.get("/api/auth/check", cookies=valid_cookie()).json()
    assert body["logged_in"] is True
    assert body["email"] == "ana@example.com"
    assert body["username"] == "ana"


def test_logout_clears_session_cookie(client):
    resp = client.post("/api/auth/logout", cookies=valid_cookie())
    assert 'session=""' in resp.headers["set-cookie"] or "session=;" in resp.headers["set-cookie"]


class FakeResponse:
    def __init__(self, status_code, data=None):
        self.status_code = status_code
        self._data = data or {}
        self.text = str(self._data)

    def json(self):
        return self._data


def fake_http_client(token_resp, userinfo_resp):
    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **k):
            return token_resp

        async def get(self, *a, **k):
            return userinfo_resp

    return FakeClient


def start_flow(client):
    """Inicia el flujo y devuelve los parámetros de la URL de autorización."""
    resp = client.post("/api/auth/oauth2/start")
    url = resp.json()["authorization_url"]
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def verifier_cookie(client, state):
    return client.cookies.get(f"oauth_cv_{state}")


def test_start_keeps_the_code_verifier_out_of_the_url(client):
    params = start_flow(client)
    verifier = verifier_cookie(client, params["state"])
    digest = hashlib.sha256(verifier.encode()).digest()
    assert params["code_challenge"] == base64.urlsafe_b64encode(digest).decode().rstrip("=")
    padded = params["state"] + "=" * (-len(params["state"]) % 4)
    assert verifier.encode() not in base64.urlsafe_b64decode(padded)
    assert verifier not in str(params)


def test_callback_sets_signed_session_cookie_only(client, monkeypatch):
    monkeypatch.setattr(routes.httpx, "AsyncClient", fake_http_client(
        FakeResponse(200, {"access_token": "t"}),
        FakeResponse(200, {"sub": "42", "email": "ana@example.com", "preferred_username": "ana"}),
    ))
    state = start_flow(client)["state"]
    resp = client.get(f"/oauth/callback?code=c&state={state}")
    assert resp.status_code == 302 and resp.headers["location"] == "/"
    assert "session" in resp.cookies
    assert "logged_in" not in resp.cookies
    assert verifier_cookie(client, state) is None
    assert client.get("/api/auth/check", cookies={"session": resp.cookies["session"]}).json()["user_id"] == "42"


def test_callback_rejects_a_flow_started_in_another_browser(client, monkeypatch):
    monkeypatch.setattr(routes.httpx, "AsyncClient", fake_http_client(
        FakeResponse(200, {"access_token": "t"}),
        FakeResponse(200, {"sub": "42", "email": "ana@example.com"}),
    ))
    state = start_flow(client)["state"]
    client.cookies.clear()
    resp = client.get(f"/oauth/callback?code=c&state={state}")
    assert resp.headers["location"].startswith("/login?error=")
    assert "session" not in resp.cookies


def test_callback_fails_closed_when_userinfo_fails(client, monkeypatch):
    monkeypatch.setattr(routes.httpx, "AsyncClient", fake_http_client(
        FakeResponse(200, {"access_token": "t"}), FakeResponse(500),
    ))
    state = start_flow(client)["state"]
    resp = client.get(f"/oauth/callback?code=c&state={state}")
    assert resp.headers["location"].startswith("/login?error=")
    assert "session" not in resp.cookies


def test_start_asks_for_the_email_that_owns_the_history(client):
    # Sin el scope email, /userinfo no lo devuelve y el historial cambia de dueño
    assert start_flow(client)["scope"] == "openid profile email"
