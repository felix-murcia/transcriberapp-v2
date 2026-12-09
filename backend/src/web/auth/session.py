"""Signed session tokens (HMAC-SHA256) so session cookies cannot be forged."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Optional


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload_b64: str, secret: str) -> str:
    return _b64(hmac.new(secret.encode(), payload_b64.encode(), hashlib.sha256).digest())


def create_session_token(data: dict, secret: str, ttl: int = 86400, now: Optional[float] = None) -> str:
    if not secret:
        raise ValueError("Session secret must not be empty")
    issued = time.time() if now is None else now
    payload = _b64(json.dumps({**data, "exp": issued + ttl}).encode())
    return f"{payload}.{_sign(payload, secret)}"


def verify_session_token(token, secret: str, now: Optional[float] = None) -> Optional[dict]:
    """Return the payload if the token is authentic and not expired, else None."""
    if not token or not secret or not isinstance(token, str):
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None
    payload_b64, signature = parts
    if not hmac.compare_digest(signature, _sign(payload_b64, secret)):
        return None
    try:
        payload = json.loads(_unb64(payload_b64))
    except ValueError:
        return None
    current = time.time() if now is None else now
    if not isinstance(payload, dict) or payload.get("exp", 0) < current:
        return None
    return payload
