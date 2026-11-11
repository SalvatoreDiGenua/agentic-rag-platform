"""The stream exposes the final answer and its verification status."""

import json
from unittest.mock import Mock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agents.langchaing_rag import build_langchain_conversation_agent
from app.agents.langgraph_rag import build_langgraph_conversation_agent
from app.api import conversations
from app.dependencies.conversation import get_conversation_service
from app.models.agent_runtime import AgentRuntime
from app.models.agent_settings import AgentType
from app.models.conversation import ConversationMessage
from app.models.document import DocumentSourceSpan
from app.models.retrieval import RetrievalMode
from app.services.conversation import ConversationService
from app.services.retrieval import RetrievalOutcome
from tests.helpers import (
    FakeRetrievalService,
    ScriptedChatModel,
    make_chunk,
    make_context,
    question_route_message,
    tool_call_message,
)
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
        repository, AgentRuntime(build_langchain_conversation_agent(model), context)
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


def test_langgraph_stream_persists_workflow_activity_without_the_routing_tool_call():
    class Service(ConversationService):
        def exists(self, conversation_id):
            return True

    answer = "Il preavviso è di trenta giorni."
    repository = FakeConversationRepository()
    model = ScriptedChatModel(responses=[question_route_message(), AIMessage(answer)])
    context = make_context(FakeRetrievalService([make_chunk(answer)]))
    service = Service(
        repository,
        AgentRuntime(
            build_langgraph_conversation_agent(model), context, AgentType.LANGGRAPH
        ),
    )
    api = FastAPI()
    api.include_router(conversations.router, prefix="/conversations")
    api.dependency_overrides[get_conversation_service] = lambda: service

    response = TestClient(api).post(
        f"/conversations/{uuid4()}/messages/stream",
        json={"query": "Qual è il preavviso?"},
    )

    assert response.status_code == 200
    events = [json.loads(line) for line in response.text.splitlines()]
    activity = [event["step"] for event in events if event["type"] == "tool_activity"]
    assert [(step["name"], step["status"]) for step in activity] == [
        ("search_knowledge_base", "running"),
        ("search_knowledge_base", "success"),
        ("grade_retrieved_chunks", "running"),
        ("grade_retrieved_chunks", "success"),
        ("check_answer_grounding", "running"),
        ("check_answer_grounding", "success"),
    ]
    assert events[-3] == {"type": "content", "delta": answer}
    assert events[-1]["agent_type"] == "langgraph"
    assert events[-1]["verification_status"] == "verified"
    assert [
        step.model_dump() for step in repository.messages[-1].tool_activity
    ] == activity[1::2]


def test_langchain_uses_runtime_mode_and_ignores_legacy_request_override():
    repository = FakeConversationRepository()
    repository.exists = Mock(return_value=True)
    retrieval = FakeRetrievalService()
    retrieval.retrieve_mode = Mock(
        return_value=RetrievalOutcome([], RetrievalMode.VECTOR, "not_indexed")
    )
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "search_knowledge_base",
                {"query": "Bicycle", "depth_search": "normal"},
                "search-1",
            ),
            AIMessage("I could not find documentary evidence."),
        ]
    )
    context = make_context(retrieval)
    context.retrieval_mode = RetrievalMode.HYBRID
    service = ConversationService(
        repository,
        AgentRuntime(build_langchain_conversation_agent(model), context),
    )
    api = FastAPI()
    api.include_router(conversations.router, prefix="/conversations")
    api.dependency_overrides[get_conversation_service] = lambda: service
    response = TestClient(api).post(
        f"/conversations/{uuid4()}/messages/stream",
        json={"query": "Bicycle", "retrieval_mode": "vector"},
    )
    assert response.status_code == 200
    assert retrieval.retrieve_mode.call_args.kwargs["mode"] == RetrievalMode.HYBRID
    assert "hybrid → vector (not_indexed)" in response.text


def test_stream_sends_each_source_span_on_its_own_page():
    document_id = uuid4()
    quote_1 = "La sede legale si trova"
    quote_2 = "a Milano."
    spans = [
        DocumentSourceSpan(
            page_id=uuid4(),
            page_number=4,
            start_offset=0,
            end_offset=len(quote_1),
            text=quote_1,
        ),
        DocumentSourceSpan(
            page_id=uuid4(),
            page_number=5,
            start_offset=0,
            end_offset=len(quote_2),
            text=quote_2,
        ),
    ]
    resource = make_chunk(f"{quote_1} {quote_2}", page_id=spans[0].page_id).model_copy(
        update={"document_id": document_id, "page_number": 4, "source_spans": spans}
    )

    class Service:
        def exists(self, conversation_id):
            return True

        def stream_message_with_agent(self, conversation_id, content):
            user = ConversationMessage(
                id=uuid4(),
                conversation_id=conversation_id,
                role="user",
                content=content,
                created_at=None,
            )
            assistant = ConversationMessage(
                id=uuid4(),
                conversation_id=conversation_id,
                role="assistant",
                content="A Milano.",
                created_at=None,
                verification_status="verified",
                resources=[resource],
            )
            yield user, assistant

    api = FastAPI()
    api.include_router(conversations.router, prefix="/conversations")
    api.dependency_overrides[get_conversation_service] = Service

    response = TestClient(api).post(
        f"/conversations/{uuid4()}/messages/stream", json={"query": "Dov'è la sede?"}
    )

    assert response.status_code == 200
    events = [json.loads(line) for line in response.text.splitlines()]
    references = next(
        event["references"] for event in events if event["type"] == "citations"
    )
    assert [(ref["page_number"], ref["text_quote"]) for ref in references] == [
        (4, quote_1),
        (5, quote_2),
    ]
    assert all(ref["document_id"] == str(document_id) for ref in references)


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
