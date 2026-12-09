"""Origin check for state-changing requests (defence in depth on top of SameSite=Lax)."""
from backend.src.infrastructure.settings import Settings
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _trusted_hosts(request: Request) -> set:
    hosts = {request.headers.get("host", "")}
    forwarded = request.headers.get("x-forwarded-host")
    if forwarded:
        hosts.add(forwarded.split(",")[0].strip())
    for origin in Settings.from_env().cors_allowed_origins:
        hosts.add(urlsplit(origin).netloc)
    hosts.discard("")
    return hosts


def is_cross_site(request: Request) -> bool:
    """True if a browser-declared Origin/Referer points somewhere other than this app."""
    if request.method in SAFE_METHODS:
        return False
    declared = request.headers.get("origin") or request.headers.get("referer")
    if not declared:
        return False  # non-browser clients (curl, server-to-server) send neither
    return urlsplit(declared).netloc not in _trusted_hosts(request)


async def csrf_origin_middleware(request: Request, call_next):
    if is_cross_site(request):
        return JSONResponse(status_code=403, content={"detail": "Origen no permitido"})
    return await call_next(request)
