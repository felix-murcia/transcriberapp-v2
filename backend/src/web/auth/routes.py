"""OAuth2 PKCE authentication routes for TranscriberApp v2."""

import secrets
import base64
import hashlib
from backend.src.infrastructure.settings import Settings
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from backend.src.infrastructure.logging.logging_config import setup_logging
from backend.src.web.auth.dependencies import SESSION_COOKIE, get_current_user_or_none, get_session_secret
from backend.src.web.auth.session import create_session_token

logger = setup_logging("transcribeapp")

router = APIRouter(tags=["auth"])

# Una cookie por flujo liga el state y el code_verifier al navegador que lo inició
_VERIFIER_COOKIE_PREFIX = "oauth_cv_"
_VERIFIER_COOKIE_PATH = "/oauth/callback"
_FLOW_EXPIRY_SECONDS = 300


def _get_config() -> dict:
    s = Settings.from_env()
    return {
        "oauth2_url": s.oauth2_url,
        "oauth2_internal_url": s.oauth2_internal_url,
        "client_id": s.oauth2_client_id,
        "client_secret": s.oauth2_client_secret,
        "redirect_uri": s.oauth2_redirect_uri,
        "token_endpoint": s.oauth2_token_endpoint,
        "userinfo_endpoint": s.oauth2_userinfo_endpoint,
    }


def _generate_code_verifier() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")


def _generate_code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


@router.post("/api/auth/oauth2/start")
async def start_oauth2_flow(request: Request):
    if get_current_user_or_none(request):
        return JSONResponse(status_code=400, content={"success": False, "error": "Ya hay una sesión activa"})

    try:
        code_verifier = _generate_code_verifier()
        code_challenge = _generate_code_challenge(code_verifier)
        state = secrets.token_urlsafe(16)
        config = _get_config()

        params = {
            "response_type": "code",
            "client_id": config["client_id"],
            "redirect_uri": config["redirect_uri"],
            "scope": "openid profile read write",
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": state,
            "prompt": "login",
        }

        auth_url = f"{config['oauth2_url']}/oauth2/authorize?{urlencode(params)}"
        logger.info(f"[OAUTH_START] URL generada: {auth_url[:100]}...")

        response = JSONResponse(content={"success": True, "authorization_url": auth_url})
        response.set_cookie(
            f"{_VERIFIER_COOKIE_PREFIX}{state}", code_verifier,
            httponly=True, secure=config["oauth2_url"].startswith("https"), samesite="lax",
            max_age=_FLOW_EXPIRY_SECONDS, path=_VERIFIER_COOKIE_PATH,
        )
        return response

    except Exception as e:
        logger.error(f"[OAUTH_START] Error: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"success": False, "error": str(e)})


@router.get("/oauth/callback")
async def oauth_callback(request: Request):
    code = request.query_params.get("code")
    error = request.query_params.get("error")
    state = request.query_params.get("state")

    if error:
        return RedirectResponse(url=f"/login?error={error}", status_code=302)
    if not code or not state:
        return RedirectResponse(url="/login?error=missing_params", status_code=302)

    verifier_cookie = f"{_VERIFIER_COOKIE_PREFIX}{state}"
    code_verifier = request.cookies.get(verifier_cookie)
    if not code_verifier:
        logger.warning("[OAUTH_CALLBACK] State no iniciado en este navegador o caducado")
        return RedirectResponse(url="/login?error=session_expired", status_code=302)

    config = _get_config()
    token_url = f"{config['oauth2_internal_url']}{config['token_endpoint']}"
    basic_token = base64.b64encode(f"{config['client_id']}:{config['client_secret']}".encode()).decode()

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            token_resp = await client.post(
                token_url,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": config["redirect_uri"],
                    "code_verifier": code_verifier,
                },
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Authorization": f"Basic {basic_token}",
                },
            )

            logger.info(f"[OAUTH_CALLBACK] Token response: {token_resp.status_code}")

            if token_resp.status_code != 200:
                logger.error(f"[OAUTH_CALLBACK] Token error: {token_resp.text}")
                return RedirectResponse(url="/login?error=token_exchange_failed", status_code=302)

            token_data = token_resp.json()
            access_token = token_data.get("access_token")

            userinfo_resp = await client.get(
                f"{config['oauth2_internal_url']}{config['userinfo_endpoint']}",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if userinfo_resp.status_code != 200:
                logger.error(f"[OAUTH_CALLBACK] Userinfo error: {userinfo_resp.status_code}")
                return RedirectResponse(url="/login?error=userinfo_failed", status_code=302)
            user_info = userinfo_resp.json()

        session_token = create_session_token(
            {
                "sub": str(user_info.get("sub", "")),
                "email": user_info.get("email", ""),
                "username": user_info.get("preferred_username", user_info.get("name", "user")),
            },
            get_session_secret(),
            ttl=86400,
        )
        is_secure = config["oauth2_url"].startswith("https")
        response = RedirectResponse(url="/", status_code=302)
        response.set_cookie(
            SESSION_COOKIE, session_token, httponly=True, secure=is_secure, samesite="lax", max_age=86400
        )

        response.delete_cookie(verifier_cookie, path=_VERIFIER_COOKIE_PATH)

        logger.info(f"[OAUTH_CALLBACK] Login exitoso: {user_info.get('preferred_username', 'user')}")
        return response

    except Exception as e:
        logger.error(f"[OAUTH_CALLBACK] Error: {e}", exc_info=True)
        return RedirectResponse(url=f"/login?error=internal_error", status_code=302)


@router.get("/api/auth/check")
async def check_auth(request: Request):
    user = get_current_user_or_none(request)
    if user:
        return {
            "logged_in": True,
            "user_id": user.get("sub"),
            "username": user.get("username"),
            "email": user.get("email"),
        }
    return {"logged_in": False}


@router.post("/api/auth/logout")
async def logout(request: Request):
    response = JSONResponse(content={"success": True})
    response.delete_cookie(SESSION_COOKIE)
    return response
