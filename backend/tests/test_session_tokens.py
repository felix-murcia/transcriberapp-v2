"""Tests for signed session tokens (C1: cookies must not be forgeable)."""
import pytest

from backend.src.web.auth.session import create_session_token, verify_session_token

SECRET = "x" * 32
USER = {"sub": "42", "email": "ana@example.com", "username": "ana"}


def test_valid_token_returns_original_payload():
    token = create_session_token(USER, SECRET, ttl=60, now=1000)
    payload = verify_session_token(token, SECRET, now=1010)
    assert payload["sub"] == "42"
    assert payload["email"] == "ana@example.com"


def test_token_signed_with_other_secret_is_rejected():
    token = create_session_token(USER, "y" * 32, ttl=60, now=1000)
    assert verify_session_token(token, SECRET, now=1010) is None


def test_tampered_payload_is_rejected():
    token = create_session_token(USER, SECRET, ttl=60, now=1000)
    _, signature = token.split(".")
    forged = create_session_token({**USER, "sub": "1"}, "z" * 32, ttl=60, now=1000)
    forged_payload, _ = forged.split(".")
    assert verify_session_token(f"{forged_payload}.{signature}", SECRET, now=1010) is None


def test_expired_token_is_rejected():
    token = create_session_token(USER, SECRET, ttl=60, now=1000)
    assert verify_session_token(token, SECRET, now=1061) is None


@pytest.mark.parametrize("garbage", ["", "true", "a.b", "a.b.c", None])
def test_garbage_values_are_rejected(garbage):
    assert verify_session_token(garbage, SECRET, now=1000) is None


def test_empty_secret_is_refused():
    with pytest.raises(ValueError):
        create_session_token(USER, "", ttl=60)
