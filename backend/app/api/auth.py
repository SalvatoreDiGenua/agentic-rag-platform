# Le rotte di autenticazione aprono e chiudono la sessione tramite un cookie firmato e
# gestito dal browser.
"""Login endpoints. A server-signed HttpOnly cookie stores the session."""

import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from ..config import Settings, get_settings
from ..dependencies.auth import check_request_origin, require_user
from ..security.sessions import (
    COOKIE_NAME,
    SESSION_LIFETIME_SECONDS,
    check_password,
    create_session,
)

router = APIRouter(tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class AuthUserResponse(BaseModel):
    id: str


@router.post("/login", response_model=AuthUserResponse)
def login(
    payload: LoginRequest,
    response: Response,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> AuthUserResponse:
    check_request_origin(request, settings)
    username = settings.auth_username
    password_hash = settings.auth_password_hash
    secret = settings.auth_session_secret
    if (
        not username
        or not password_hash
        or not secret
        or len(secret.get_secret_value()) < 32
    ):
        raise HTTPException(status_code=503, detail="Authentication is not configured")

    if not (
        hmac.compare_digest(payload.username, username)
        and check_password(payload.password, password_hash)
    ):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    # HttpOnly impedisce al codice JavaScript della pagina di leggere il cookie.
    response.set_cookie(
        key=COOKIE_NAME,
        value=create_session(username, secret.get_secret_value()),
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        max_age=SESSION_LIFETIME_SECONDS,
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return AuthUserResponse(id=username)


@router.get("/me", response_model=AuthUserResponse)
def me(response: Response, user: str = Depends(require_user)) -> AuthUserResponse:
    response.headers["Cache-Control"] = "no-store"
    return AuthUserResponse(id=user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> None:
    check_request_origin(request, settings)
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
