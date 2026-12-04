# Uno stato di instradamento non risolto resta una risposta HTTP ordinaria. Lo streaming
# parte solo quando il perimetro della conversazione è confermato.

"""The start endpoint is authenticated and never streams an unresolved question."""

from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.conversations import router
from app.config import get_settings
from app.dependencies.auth import require_user
from app.dependencies.collection_routing import get_collection_routing_service
from app.models.conversation_start import StartConversationResult
from app.security.sessions import COOKIE_NAME, create_session


@pytest.fixture
def client():
    api = FastAPI()
    api.include_router(
        router, prefix="/conversations", dependencies=[Depends(require_user)]
    )
    secret = "isolated-routing-endpoint-test-secret"
    settings = SimpleNamespace(
        auth_username="tester",
        auth_session_secret=SecretStr(secret),
        cors_origins="http://testserver",
    )
    service = Mock()
    api.dependency_overrides[get_settings] = lambda: settings
    api.dependency_overrides[get_collection_routing_service] = lambda: service
    with TestClient(api) as test_client:
        yield test_client, service, create_session("tester", secret)


def test_start_requires_authentication_before_router_call(client):
    http, service, _ = client
    assert (
        http.post("/conversations/start", json={"query": "AI Act"}).status_code == 401
    )
    service.start.assert_not_called()


@pytest.mark.parametrize("status", ["ambiguous", "no_match", "unavailable"])
def test_unresolved_response_does_not_create_or_stream_a_conversation(client, status):
    http, service, cookie = client
    http.cookies.set(COOKIE_NAME, cookie)
    service.start.return_value = StartConversationResult(
        status=status, reason="Scegli la raccolta.", mode="automatic", elapsed_ms=1
    )
    response = http.post(
        "/conversations/start", json={"query": "Obblighi del fornitore?"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == status
    assert response.json()["conversation"] is None
    service.start.assert_called_once()


def test_missing_manual_collection_is_404(client):
    http, service, cookie = client
    http.cookies.set(COOKIE_NAME, cookie)
    service.start.side_effect = LookupError("Removed collection")
    response = http.post(
        "/conversations/start",
        json={"query": "AI Act", "mode": "manual", "collection_id": str(uuid4())},
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"query": "   "},
        {"query": "x" * 10001},
        {"query": "AI Act", "collection_id": str(uuid4())},
        {"query": "AI Act", "mode": "all_collections"},
    ],
)
def test_invalid_start_requests_never_reach_router(client, payload):
    http, service, cookie = client
    http.cookies.set(COOKIE_NAME, cookie)
    assert http.post("/conversations/start", json=payload).status_code == 422
    service.start.assert_not_called()


def test_start_rejects_cross_origin_cookie_requests(client):
    http, service, cookie = client
    http.cookies.set(COOKIE_NAME, cookie)
    assert (
        http.post(
            "/conversations/start",
            json={"query": "AI Act"},
            headers={"Origin": "https://foreign.example"},
        ).status_code
        == 403
    )
    service.start.assert_not_called()
