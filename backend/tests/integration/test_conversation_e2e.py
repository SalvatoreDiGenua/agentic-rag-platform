"""End-to-end: FastAPI + Postgres reale + agent vero (con LLM e embedding finti).

Verifica il cablaggio completo delle dipendenze: endpoint -> ConversationService ->
agent compilato (cache) -> tool -> RetrievalService -> repository Postgres.
"""
import os
from urllib.parse import urlparse

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    DATABASE_URL is None, reason="TEST_DATABASE_URL non impostata"
)

DIM = 768


class FakeEmbeddingService:
    """Embedding finto: ogni parola chiave accende una dimensione diversa."""

    KEYWORDS = ["preavviso", "penale", "sede"]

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

    from tests.helpers import ScriptedChatModel, make_validation_service, tool_call_message

    url = urlparse(DATABASE_URL.replace("+psycopg", ""))
    for key, value in {
        "EMBEDDING_MODEL": "fake", "OMNIROUTE_URL": "http://fake", "OMNIROUTE_API_KEY": "k",
        "OMNIROUTE_MODEL": "fake", "OPEN_AI_URL": "http://fake",
        "POSTGRES_HOST": url.hostname, "POSTGRES_PORT": str(url.port or 5432),
        "POSTGRES_DB": url.path.lstrip("/"), "POSTGRES_USER": url.username,
        "POSTGRES_PASSWORD": url.password, "AGENT_HISTORY_WINDOW": "6",
    }.items():
        monkeypatch.setenv(key, value)

    from app.dependencies import config, database

    config.get_settings.cache_clear()
    database.get_engine.cache_clear()

    from app.agents import conversational_rag
    from app.database.base import Base
    from app.database import conversation as _c, document as _d  # noqa: F401
    from app.dependencies.embedding import get_embedding_service
    from app.dependencies.validation import get_validation_service
    from app.main import app

    script = [
        tool_call_message("list_documents", {}, "c0"),
        tool_call_message("search_knowledge_base", {"query": "preavviso del contratto", "depth_search": "normal"}, "c1"),
        tool_call_message("grade_retrieved_chunks", {"question": "Qual è il preavviso?"}, "c2"),
        tool_call_message("check_answer_grounding", {"draft_answer": "Il preavviso è di trenta giorni."}, "c3"),
        AIMessage(content="Il preavviso è di trenta giorni."),
    ]
    conversational_rag.get_conversation_agent.cache_clear()
    monkeypatch.setattr(
        conversational_rag, "get_open_ai_model", lambda: ScriptedChatModel(responses=script)
    )
    app.dependency_overrides[get_embedding_service] = lambda: FakeEmbeddingService()
    app.dependency_overrides[get_validation_service] = lambda: make_validation_service()

    engine = database.get_engine()
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)

    yield TestClient(app)

    app.dependency_overrides.clear()
    conversational_rag.get_conversation_agent.cache_clear()
    with Session(engine) as session:
        session.execute(text("DELETE FROM conversations"))
        session.execute(text("DELETE FROM documents"))
        session.commit()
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
        pages = [DocumentPage(document_id=document.id, page_number=i + 1, text=t) for i, t in enumerate(texts)]
        chunks = [
            DocumentChunk(id=None, page_id=p.id, chunk_index=0, text=p.text, embedding=embedder.embed(p.text))
            for p in pages
        ]
        repo.insert(document, pages, chunks)


def test_conversation_message_runs_the_whole_validated_flow(client):
    _seed_document()

    conversation = client.post("/conversations").json()
    response = client.post(
        f"/conversations/{conversation['id']}/messages",
        data={"query": "Qual è il preavviso?"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["assistant_message"]["content"] == "Il preavviso è di trenta giorni."
    resources = body["assistant_message"]["resources"]
    assert [r["document_name"] for r in resources] == ["contratto.pdf"]
    assert "trenta giorni" in resources[0]["text"]

    saved = client.get(f"/conversations/{conversation['id']}").json()
    assert [m["role"] for m in saved["messages"]] == ["user", "assistant"]
