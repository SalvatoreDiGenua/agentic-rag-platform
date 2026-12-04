# L'ordine degli eventi NDJSON e le citazioni ricaricate dalla cronologia devono
# descrivere lo stesso turno, anche quando cambia il tipo di agente.

"""The stream exposes the final answer and its verification status."""

import json
from unittest.mock import Mock
from uuid import uuid4

import pytest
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
from app.models.query_understanding import QueryInterpretation, QueryVariant
from app.models.retrieval import RetrievalMode
from app.models.validation import GroundingVerdict, RelevanceGrade, SupportedClaim
from app.services.conversation import ConversationService
from app.services.retrieval import RetrievalOutcome
from tests.helpers import (
    FakeConversationRepository,
    FakeRetrievalService,
    QueryAwareRetrievalService,
    ScriptedChatModel,
    make_chunk,
    make_context,
    make_validation_service,
    question_route_message,
    tool_call_message,
)


@pytest.mark.parametrize("grounded", [True, False])
def test_enabled_planner_stream_and_reload_only_verified_page_spans(grounded):
    query, question = "definition query", "Qual è la definizione?"
    quote1, quote2 = "I sistemi militari", "sono esclusi."
    spans = [
        DocumentSourceSpan(
            page_id=uuid4(), page_number=n, start_offset=0, end_offset=len(q), text=q
        )
        for n, q in [(4, quote1), (5, quote2)]
    ]
    defining = make_chunk(f"{quote1} {quote2}", page_id=spans[0].page_id).model_copy(
        update={"source_spans": spans, "page_number": 4}
    )
    intro = make_chunk("Introduzione generica.")
    retrieval = QueryAwareRetrievalService(
        {(RetrievalMode.VECTOR, query): [intro, defining]}
    )
    verdict = (
        GroundingVerdict(
            grounded=True,
            supported_claims=[
                SupportedClaim(claim=defining.text, evidence_numbers=[1])
            ],
        )
        if grounded
        else RuntimeError("judge unavailable")
    )
    validation = make_validation_service(
        grade=RelevanceGrade(relevant_chunk_numbers=[2], covers_question=True),
        verdict=verdict,
    )
    context = make_context(retrieval, validation)
    context.query_understanding_enabled = True
    interpretation = QueryInterpretation(
        standalone_question=question, primary=QueryVariant(query=query)
    )
    interpretation._planner_status = "success"
    context.planner = Mock()
    context.planner.interpret.return_value = interpretation
    model = ScriptedChatModel(
        responses=[question_route_message(), AIMessage(defining.text)]
    )
    repository = FakeConversationRepository()
    repository.exists = Mock(return_value=True)
    service = ConversationService(
        repository,
        AgentRuntime(
            build_langgraph_conversation_agent(model), context, AgentType.LANGGRAPH
        ),
    )
    api = FastAPI()
    api.include_router(conversations.router, prefix="/conversations")
    api.dependency_overrides[get_conversation_service] = lambda: service
    conversation_id = uuid4()
    response = TestClient(api).post(
        f"/conversations/{conversation_id}/messages/stream", json={"query": question}
    )
    assert response.status_code == 200
    events = [json.loads(line) for line in response.text.splitlines()]
    refs = next(event["references"] for event in events if event["type"] == "citations")
    saved = repository.get_messages(conversation_id)[-1]
    assert events[-1]["verification_status"] == (
        "verified" if grounded else "unavailable"
    )
    assert [(r["page_number"], r["text_quote"]) for r in refs] == (
        [(4, quote1), (5, quote2)] if grounded else []
    )
    assert [r.chunk_id for r in saved.resources] == (
        [defining.chunk_id] if grounded else []
    )
    assert intro.chunk_id in context.rejected_chunk_ids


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
    context.turn_metrics_enabled = True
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
