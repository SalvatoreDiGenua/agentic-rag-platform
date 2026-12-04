# PostgreSQL e gli agenti sono reali. Le risposte del modello e gli embedding sono
# deterministici per poter confrontare le citazioni salvate dopo il cambio di agente.

"""End-to-end: FastAPI + Postgres reale + agent vero (con LLM e embedding finti).

Verifica il cablaggio completo delle dipendenze: endpoint -> ConversationService ->
agent compilato (cache) -> tool -> RetrievalService -> repository Postgres.
"""

import json
import os
from urllib.parse import urlparse
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import text
from sqlalchemy.orm import Session

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    DATABASE_URL is None, reason="TEST_DATABASE_URL non impostata"
)

DIM = 768
TEST_SESSION_SECRET = "conversation-e2e-test-secret-at-least-32-characters"


class FakeEmbeddingService:
    """Embedding finto: ogni parola chiave accende una dimensione diversa."""

    KEYWORDS = ("preavviso", "penale", "sede")

    def embed(self, text_: str) -> list[float]:
        v = [0.0] * DIM
        for i, word in enumerate(self.KEYWORDS):
            if word in text_.lower():
                v[i] = 1.0
        if not any(v):
            v[DIM - 1] = 1.0
        return v

    def embed_many(self, texts):
        return [self.embed(t) for t in texts]


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from tests.helpers import (
        ScriptedChatModel,
        make_validation_service,
        question_route_message,
        tool_call_message,
    )

    url = urlparse(DATABASE_URL.replace("+psycopg", ""))
    for key, value in {
        "EMBEDDING_MODEL": "fake",
        "OMNIROUTE_URL": "http://fake",
        "OMNIROUTE_API_KEY": "k",
        "OMNIROUTE_MODEL": "fake",
        "OPEN_AI_URL": "http://fake",
        "POSTGRES_HOST": url.hostname,
        "POSTGRES_PORT": str(url.port or 5432),
        "POSTGRES_DB": url.path.lstrip("/"),
        "POSTGRES_USER": url.username,
        "POSTGRES_PASSWORD": url.password,
        "AGENT_HISTORY_WINDOW": "6",
        "AUTH_USERNAME": "operator",
        "AUTH_SESSION_SECRET": TEST_SESSION_SECRET,
    }.items():
        monkeypatch.setenv(key, value)

    from app import config
    from app.dependencies import database

    config.get_settings.cache_clear()
    database.get_engine.cache_clear()

    from app.agents import langchaing_rag, langgraph_rag
    from app.database.initialize_db import create_tables
    from app.dependencies.retrieval import (
        get_query_embedding_factory,
        get_query_reranker_factory,
    )
    from app.dependencies.validation import get_validation_service
    from app.main import app
    from app.models.validation import GroundingVerdict, SupportedClaim
    from app.security.sessions import COOKIE_NAME, create_session
    from app.services.embedding import get_embedding_service

    def model(query, question, answer):
        return ScriptedChatModel(
            responses=[
                tool_call_message("list_documents", {}, "c0"),
                tool_call_message(
                    "search_knowledge_base",
                    {"query": query, "depth_search": "normal"},
                    "c1",
                ),
                tool_call_message(
                    "grade_retrieved_chunks", {"question": question}, "c2"
                ),
                tool_call_message(
                    "check_answer_grounding", {"draft_answer": answer}, "c3"
                ),
                AIMessage(content=answer),
            ]
        )

    langchaing_rag.get_langchain_conversation_agent.cache_clear()
    monkeypatch.setattr(
        langchaing_rag,
        "get_open_ai_model",
        lambda: model(
            "preavviso del contratto",
            "Qual è il preavviso?",
            "Il preavviso è di trenta giorni.",
        ),
    )
    langgraph_rag.get_langgraph_conversation_agent.cache_clear()
    monkeypatch.setattr(
        langgraph_rag,
        "get_open_ai_model",
        lambda: ScriptedChatModel(
            responses=[
                question_route_message(),
                AIMessage("La sede legale è a Milano."),
                question_route_message(standalone_question="Dov'è la sede?"),
                AIMessage("La sede legale è a Milano."),
            ]
        ),
    )
    app.dependency_overrides[get_embedding_service] = lambda: FakeEmbeddingService()
    app.dependency_overrides[get_query_embedding_factory] = lambda: FakeEmbeddingService
    app.dependency_overrides[get_query_reranker_factory] = lambda: lambda: None
    app.dependency_overrides[get_validation_service] = lambda: make_validation_service(
        verdict=GroundingVerdict(
            grounded=True,
            supported_claims=[
                SupportedClaim(claim="Dato contrattuale.", evidence_numbers=[1])
            ],
        )
    )

    engine = database.get_engine()
    create_tables()

    try:
        with TestClient(app) as client:
            client.cookies.set(
                COOKIE_NAME, create_session("operator", TEST_SESSION_SECRET)
            )
            yield client
    finally:
        app.dependency_overrides.clear()
        langchaing_rag.get_langchain_conversation_agent.cache_clear()
        langgraph_rag.get_langgraph_conversation_agent.cache_clear()
        with Session(engine) as session:
            session.execute(text("DELETE FROM conversations"))
            session.execute(text("DELETE FROM documents"))
            session.execute(text("DELETE FROM agent_settings"))
            session.commit()
        engine.dispose()
        config.get_settings.cache_clear()
        database.get_engine.cache_clear()


def _seed_document():
    from app.config import get_settings
    from app.dependencies.database import get_engine
    from app.models.document import (
        Document,
        DocumentChunk,
        DocumentPage,
        DocumentSourceSpan,
    )
    from app.repositories.document.postgres import PostgresDocumentRepository

    embedder = FakeEmbeddingService()
    with Session(get_engine()) as session:
        repo = PostgresDocumentRepository(
            session, embedding_model=get_settings().embedding_model
        )
        document = Document(name="contratto.pdf", content=b"%PDF", uploaded_at=None)
        texts = [
            "Il preavviso è di trenta giorni.",
            "La sede legale si trova",
            "a Milano.",
        ]
        pages = [
            DocumentPage(document_id=document.id, page_number=i + 1, text=t)
            for i, t in enumerate(texts)
        ]
        sede_page, next_page = pages[1:]
        sede_spans = [
            DocumentSourceSpan(
                page_id=page.id,
                page_number=page.page_number,
                start_offset=0,
                end_offset=len(page.text),
                text=page.text,
            )
            for page in (sede_page, next_page)
        ]
        parent_id = uuid4()
        first_leaf = "La sede legale"
        second_leaf = f"{sede_page.text[3:]} {next_page.text}"
        chunks = [
            DocumentChunk(
                id=None,
                page_id=pages[0].id,
                chunk_index=0,
                text=pages[0].text,
                embedding=embedder.embed(pages[0].text),
            ),
            DocumentChunk(
                id=parent_id,
                page_id=sede_page.id,
                chunk_index=0,
                text=f"{sede_page.text} {next_page.text}",
                embedding=None,
                source_spans=sede_spans,
            ),
            DocumentChunk(
                id=None,
                page_id=sede_page.id,
                chunk_index=1,
                text=first_leaf,
                embedding=embedder.embed(first_leaf),
                parent_id=parent_id,
                source_spans=[
                    DocumentSourceSpan(
                        page_id=sede_page.id,
                        page_number=sede_page.page_number,
                        start_offset=0,
                        end_offset=len(first_leaf),
                        text=first_leaf,
                    )
                ],
            ),
            DocumentChunk(
                id=None,
                page_id=sede_page.id,
                chunk_index=2,
                text=second_leaf,
                embedding=embedder.embed(second_leaf),
                parent_id=parent_id,
                source_spans=[
                    DocumentSourceSpan(
                        page_id=sede_page.id,
                        page_number=sede_page.page_number,
                        start_offset=3,
                        end_offset=len(sede_page.text),
                        text=sede_page.text[3:],
                    ),
                    sede_spans[1],
                ],
            ),
        ]
        repo.insert(document, pages, chunks)
    return str(parent_id)


def test_switching_agent_keeps_both_grounded_answers_in_the_same_conversation(client):
    parent_id = _seed_document()

    settings = client.put("/agent-settings", json={"active_agent": "langchain"})
    assert settings.json() == {"active_agent": "langchain", "retrieval_mode": "vector"}
    conversation = client.post("/conversations").json()
    path = f"/conversations/{conversation['id']}"
    response = client.post(f"{path}/messages", data={"query": "Qual è il preavviso?"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["assistant_message"]["content"] == "Il preavviso è di trenta giorni."
    assert body["assistant_message"]["agent_type"] == "langchain"
    resources = body["assistant_message"]["resources"]
    assert [r["document_name"] for r in resources] == ["contratto.pdf"]
    assert "trenta giorni" in resources[0]["text"]

    assert (
        client.put("/agent-settings", json={"active_agent": "altro"}).status_code == 422
    )
    settings = client.put("/agent-settings", json={"active_agent": "langgraph"})
    assert settings.json() == {"active_agent": "langgraph", "retrieval_mode": "vector"}
    assert client.get("/agent-settings").json() == settings.json()

    settings = client.put("/agent-settings", json={"retrieval_mode": "hybrid"})
    assert settings.json() == {"active_agent": "langgraph", "retrieval_mode": "hybrid"}

    response = client.post(f"{path}/messages/stream", json={"query": "Dov'è la sede?"})
    assert response.status_code == 200, response.text
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[-1]["type"] == "done", events
    assert events[-1]["agent_type"] == "langgraph"
    assert events[-1]["verification_status"] == "verified"
    assert (
        next(event for event in events if event["type"] == "content")["delta"]
        == "La sede legale è a Milano."
    )
    assert any(event["type"] == "tool_activity" for event in events)
    assert any(
        event["step"]["name"] == "search_knowledge_base"
        and (event["step"]["result"] or "").startswith("Retrieval: hybrid → vector")
        for event in events
        if event["type"] == "tool_activity"
    )
    citations = next(event for event in events if event["type"] == "citations")
    expected_fragments = [(2, "La sede legale si trova"), (3, "a Milano.")]
    expected_resources = [
        (parent_id, page_number, quote) for page_number, quote in expected_fragments
    ]
    assert [
        (reference["page_number"], reference["text_quote"])
        for reference in citations["references"]
    ] == expected_fragments

    response = client.post(f"{path}/messages", data={"query": "riprova"})
    assert response.status_code == 200, response.text
    retry_reply = response.json()["assistant_message"]
    searches = [
        json.loads(step["arguments"])["query"]
        for step in retry_reply["tool_activity"]
        if step["name"] == "search_knowledge_base"
    ]
    assert searches == ["Dov'è la sede?"]
    assert [
        (resource["chunk_id"], resource["page_number"], resource["text"])
        for resource in retry_reply["resources"]
    ] == expected_resources

    settings = client.put("/agent-settings", json={"active_agent": "langchain"})
    assert settings.json() == {"active_agent": "langchain", "retrieval_mode": "hybrid"}
    assert client.get("/agent-settings").json() == settings.json()
    saved = client.get(path).json()
    assert [(m["role"], m["agent_type"]) for m in saved["messages"]] == [
        ("user", None),
        ("assistant", "langchain"),
        ("user", None),
        ("assistant", "langgraph"),
        ("user", None),
        ("assistant", "langgraph"),
    ]
    assert saved["messages"][1]["resources"] == resources
    for message in saved["messages"][3::2]:
        assert [
            (resource["chunk_id"], resource["page_number"], resource["text"])
            for resource in message["resources"]
        ] == expected_resources
