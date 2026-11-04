"""The stream exposes the final answer and its verification status."""

import json
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agents.conversational_rag import build_conversation_agent
from app.api import conversations
from app.dependencies.conversation import get_conversation_service
from app.models.agent_runtime import AgentRuntime
from app.services.conversation import ConversationService
from tests.helpers import ScriptedChatModel, make_context, tool_call_message
from tests.test_conversation_service import FakeConversationRepository


def test_ndjson_stream_contains_tool_activity_before_the_final_answer_and_verdict():
    class Service(ConversationService):
        def exists(self, conversation_id):
            return True

    repository = FakeConversationRepository()
    context = make_context()
    context.search_attempted = True
    context.verification_status = "grounding_failed"
    context.fallback_answer = "Spiegazione RAG"
    model = ScriptedChatModel(
        responses=[
            tool_call_message("list_documents", {}, "list-1"),
            AIMessage(content="Risposta finale"),
        ]
    )
    service = Service(
        repository, AgentRuntime(build_conversation_agent(model), context)
    )
    api = FastAPI()
    api.include_router(conversations.router, prefix="/conversations")
    api.dependency_overrides[get_conversation_service] = lambda: service
    response = TestClient(api).post(
        f"/conversations/{uuid4()}/messages/stream",
        json={"query": "Una domanda"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in response.text.strip().splitlines()]
    assert [event["type"] for event in events] == [
        "tool_activity",
        "tool_activity",
        "content",
        "citations",
        "done",
    ]
    assert events[0]["step"]["status"] == "running"
    assert events[1]["step"] == repository.messages[-1].tool_activity[0].model_dump()
    assert events[2] == {"type": "content", "delta": "Spiegazione RAG"}
    assert events[-1]["verification_status"] == "grounding_failed"
    assert (
        events[-1]["assistant_created_at"]
        == repository.messages[-1].created_at.isoformat()
    )
    assert repository.messages[-1].verification_status == "grounding_failed"


def test_unknown_conversation_is_rejected_before_starting_stream():
    class Missing:
        def exists(self, conversation_id):
            return False

    api = FastAPI()
    api.include_router(conversations.router, prefix="/conversations")
    api.dependency_overrides[get_conversation_service] = Missing
    response = TestClient(api).post(
        f"/conversations/{uuid4()}/messages/stream", json={"query": "test"}
    )
    assert response.status_code == 404
