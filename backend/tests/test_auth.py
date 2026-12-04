# I test trattano hash della password, validità del cookie e accesso alle rotte protette
# come passaggi distinti della stessa sessione.

"""Regression tests for login, cookie tampering, expiry and protected routes."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.security.sessions import (
    check_password,
    create_session,
    hash_password,
    verify_session,
)

SECRET = "local-tests-very-long-session-signing-secret-123456"


def test_password_hash_roundtrip_and_bad_password():
    encoded = hash_password("correct horse battery staple")
    assert check_password("correct horse battery staple", encoded)
    assert not check_password("wrong", encoded)


def test_session_rejects_tampering_and_expiry():
    token = create_session("operator", SECRET, now=100)
    assert verify_session(token, SECRET, "operator", now=101)
    assert not verify_session(token, SECRET, "other", now=101)
    assert not verify_session(token, SECRET, "operator", now=100 + 8 * 3600)
    assert not verify_session(token + "bad", SECRET, "operator", now=101)


def test_login_me_logout_and_protected_documents():
    settings = SimpleNamespace(
        auth_username="operator",
        auth_password_hash=hash_password("long secure test password"),
        auth_session_secret=SimpleNamespace(get_secret_value=lambda: SECRET),
        auth_cookie_secure=False,
        cors_origins="http://localhost:4200,http://localhost:5200",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as client:
            assert client.get("/auth/me").status_code == 401
            assert client.get("/documents").status_code == 401
            assert client.get("/agent-settings").status_code == 401
            assert (
                client.put(
                    "/agent-settings", json={"active_agent": "langgraph"}
                ).status_code
                == 401
            )
            assert (
                client.post(
                    "/auth/login", json={"username": "operator", "password": "wrong"}
                ).status_code
                == 401
            )
            assert (
                client.post(
                    "/auth/login",
                    json={
                        "username": "operator",
                        "password": "long secure test password",
                    },
                    headers={"Origin": "https://untrusted.example"},
                ).status_code
                == 403
            )
            response = client.post(
                "/auth/login",
                json={"username": "operator", "password": "long secure test password"},
            )
            assert response.status_code == 200
            assert "httponly" in response.headers["set-cookie"].lower()
            assert response.json() == {"id": "operator"}
            assert client.get("/auth/me").json() == {"id": "operator"}
            assert client.post("/auth/logout").status_code == 204
            assert client.get("/auth/me").status_code == 401
    finally:
        app.dependency_overrides.clear()
