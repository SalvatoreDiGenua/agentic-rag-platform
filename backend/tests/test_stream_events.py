"""The stream may only expose final, agent-verified answer content."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import conversations
from app.dependencies.conversation import get_conversation_service
from app.models.conversation import ConversationMessage


class DummyService:
    def __init__(self):
        self.agent = SimpleNamespace(context=SimpleNamespace(
            verification_status="verified", verified_claims=[]
        ))

    def exists(self, conversation_id):
        return True

    def add_message_with_agent(self, conversation_id, content):
        now = datetime.now(timezone.utc)
        return (
            ConversationMessage(id=uuid4(), conversation_id=conversation_id, role="user", content=content, created_at=now),
            ConversationMessage(id=uuid4(), conversation_id=conversation_id, role="assistant", content="Risposta verificata", created_at=now),
        )


def test_ndjson_stream_contains_verified_answer_and_completion():
    api = FastAPI()
    api.include_router(conversations.router, prefix="/conversations")
    api.dependency_overrides[get_conversation_service] = DummyService
    response = TestClient(api).post(
        f"/conversations/{uuid4()}/messages/stream",
        json={"query": "Una domanda"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in response.text.strip().splitlines()]
    assert events[0] == {"type": "content", "delta": "Risposta verificata"}
    assert events[-1]["type"] == "done"
    assert events[-1]["verification_status"] == "verified"


def test_unknown_conversation_is_rejected_before_starting_stream():
    class Missing(DummyService):
        def exists(self, conversation_id):
            return False

    api = FastAPI()
    api.include_router(conversations.router, prefix="/conversations")
    api.dependency_overrides[get_conversation_service] = Missing
    response = TestClient(api).post(
        f"/conversations/{uuid4()}/messages/stream", json={"query": "test"}
    )
    assert response.status_code == 404
