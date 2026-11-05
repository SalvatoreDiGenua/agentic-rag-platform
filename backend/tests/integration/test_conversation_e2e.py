"""End-to-end: FastAPI + Postgres reale + agent vero (con LLM e embedding finti).

Verifica il cablaggio completo delle dipendenze: endpoint -> ConversationService ->
agent compilato (cache) -> tool -> RetrievalService -> repository Postgres.
"""

import json
import os
from urllib.parse import urlparse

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

    from app.dependencies import config, database

    config.get_settings.cache_clear()
    database.get_engine.cache_clear()

    from app.agents import langchaing_rag, langgraph_rag
    from app.database.initialize_db import create_tables
    from app.dependencies.embedding import get_embedding_service
    from app.dependencies.reranker import get_reranker_service
    from app.dependencies.validation import get_validation_service
    from app.main import app
    from app.models.validation import GroundingVerdict, SupportedClaim
    from app.security.sessions import COOKIE_NAME, create_session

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
        lambda: ScriptedChatModel(responses=[AIMessage("La sede legale è a Milano.")]),
    )
    app.dependency_overrides[get_embedding_service] = lambda: FakeEmbeddingService()
    app.dependency_overrides[get_reranker_service] = lambda: None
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
    from app.dependencies.database import get_engine
    from app.models.document import Document, DocumentChunk, DocumentPage
    from app.repositories.document.postgres import PostgresDocumentRepository

    embedder = FakeEmbeddingService()
    with Session(get_engine()) as session:
        repo = PostgresDocumentRepository(session)
        document = Document(name="contratto.pdf", content=b"%PDF", uploaded_at=None)
        texts = ["Il preavviso è di trenta giorni.", "La sede legale è a Milano."]
        pages = [
            DocumentPage(document_id=document.id, page_number=i + 1, text=t)
            for i, t in enumerate(texts)
        ]
        chunks = [
            DocumentChunk(
                id=None,
                page_id=p.id,
                chunk_index=0,
                text=p.text,
                embedding=embedder.embed(p.text),
            )
            for p in pages
        ]
        repo.insert(document, pages, chunks)


def test_switching_agent_keeps_both_grounded_answers_in_the_same_conversation(client):
    _seed_document()

    settings = client.put("/agent-settings", json={"active_agent": "langchain"})
    assert settings.json() == {"active_agent": "langchain"}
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
    assert settings.json() == {"active_agent": "langgraph"}
    assert client.get("/agent-settings").json() == {"active_agent": "langgraph"}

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
    citations = next(event for event in events if event["type"] == "citations")
    assert [reference["page_number"] for reference in citations["references"]] == [2]

    settings = client.put("/agent-settings", json={"active_agent": "langchain"})
    assert settings.json() == {"active_agent": "langchain"}
    assert client.get("/agent-settings").json() == {"active_agent": "langchain"}
    saved = client.get(path).json()
    assert [(m["role"], m["agent_type"]) for m in saved["messages"]] == [
        ("user", None),
        ("assistant", "langchain"),
        ("user", None),
        ("assistant", "langgraph"),
    ]
