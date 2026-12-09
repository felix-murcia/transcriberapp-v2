"""FastAPI dependencies for authentication."""


from backend.src.infrastructure.settings import Settings
from fastapi import HTTPException, Request

from backend.src.web.auth.session import verify_session_token

SESSION_COOKIE = "session"


def get_session_secret() -> str:
    return Settings.from_env().session_secret


def get_current_user_or_none(request: Request):
    """Return the authenticated user's payload, or None if the session is missing/invalid."""
    return verify_session_token(request.cookies.get(SESSION_COOKIE), get_session_secret())


def require_user(request: Request) -> dict:
    user = get_current_user_or_none(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Autenticación requerida")
    return user
