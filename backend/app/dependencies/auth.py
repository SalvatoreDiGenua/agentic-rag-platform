"""Request authentication and same-site request forgery protection."""

from fastapi import Depends, HTTPException, Request, status

from ..config import Settings, get_settings
from ..security.sessions import COOKIE_NAME, verify_session


def check_request_origin(request: Request, settings: Settings) -> None:
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return
    # Per le richieste che modificano dati si valida l'origine quando il client invia
    # l'intestazione.
    origin = request.headers.get("origin")
    # I client non browser in genere non inviano Origin.
    if origin:
        allowed = {
            value.strip().rstrip("/")
            for value in settings.cors_origins.split(",")
            if value.strip()
        }
        allowed.add(str(request.base_url).rstrip("/"))
        if origin.rstrip("/") not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Untrusted request origin"
            )


def require_user(request: Request, settings: Settings = Depends(get_settings)) -> str:
    check_request_origin(request, settings)
    username = settings.auth_username
    secret = settings.auth_session_secret
    if (
        not username
        or not secret
        or not verify_session(
            request.cookies.get(COOKIE_NAME), secret.get_secret_value(), username
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required"
        )
    return username
