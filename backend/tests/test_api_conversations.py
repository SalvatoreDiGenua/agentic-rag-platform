# I servizi sostitutivi isolano il contratto HTTP e permettono di verificare quali
# richieste raggiungono il dominio e quali operazioni escono dall'event loop.

import threading
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, insert
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api import conversations
from app.database.conversation import ConversationMessageModel, ConversationModel
from app.dependencies.conversation import (
    get_conversation_repository,
    get_conversation_service,
)
from app.dependencies.document import get_document_service
from app.dependencies.reranker import get_reranker_service
from app.dependencies.scope import get_collection_scope
from app.models.conversation import Conversation, ConversationMessage
from app.repositories.conversation.postgres import PostgresConversationRepository
from app.services.embedding import get_embedding_service


def test_retrieval_mode_is_only_configurable_in_agent_settings():
    from app.main import app

    spec = app.openapi()
    for path, method, content_type, configurable in [
        ("/retrieval", "post", "application/json", False),
        (
            "/conversations/{conversation_id}/messages",
            "post",
            "multipart/form-data",
            False,
        ),
        (
            "/conversations/{conversation_id}/messages/stream",
            "post",
            "application/json",
            False,
        ),
        ("/agent-settings", "put", "application/json", True),
    ]:
        ref = spec["paths"][path][method]["requestBody"]["content"][content_type][
            "schema"
        ]["$ref"]
        properties = spec["components"]["schemas"][ref.rsplit("/", 1)[1]]["properties"]
        assert ("retrieval_mode" in properties) == configurable


@pytest.mark.parametrize("rerank", [False, True])
def test_retrieval_api_hybrid_uses_configured_variant(monkeypatch, rerank):
    from app.api import retrieval as module
    from app.config import get_settings
    from app.dependencies.database import get_session
    from app.dependencies.retrieval import get_retrieval_service
    from app.knowledge_graph.graph_retrieval import GraphRetrievalResult
    from app.models.retrieval import RetrievalMode
    from app.services.retrieval import RetrievalService
    from tests.helpers import make_chunk

    match, foreign = (
        make_chunk("ART-6.2 establishes the limit."),
        make_chunk("ART-6.2 is a different provision."),
    )
    collection = uuid4()
    reranked = []

    class ScopedDocuments:
        collection_id = collection

        def search(self, **kwargs):
            return []

        def search_lexical(self, query, top_k):
            documents = [(collection, match), (uuid4(), foreign)]
            return [
                chunk
                for scope, chunk in documents
                if scope == self.collection_id and query in chunk.text
            ][:top_k]

    def rank(query, chunks, top_n):
        reranked.append(query)
        return chunks[:top_n]

    class PartialGraph:
        def retrieve_detailed(self, query, top_k, *, entity_ids, intent):
            return GraphRetrievalResult([], "partial_coverage", ())

    service = RetrievalService(
        SimpleNamespace(embed=lambda _: [1.0]),
        ScopedDocuments(),
        reranker_service=SimpleNamespace(rerank=rank),
        partial_graph_retrieval=PartialGraph(),
    )
    settings = SimpleNamespace(
        retrieval_lexical=True, retrieval_rerank_after_fusion=True
    )
    monkeypatch.setattr(
        module,
        "get_agent_settings",
        lambda _: SimpleNamespace(retrieval_mode=RetrievalMode.HYBRID),
    )
    app = FastAPI()
    app.include_router(module.router, prefix="/retrieval")
    app.dependency_overrides[get_session] = lambda: None
    app.dependency_overrides[get_retrieval_service] = lambda: service
    app.dependency_overrides[get_settings] = lambda: settings

    response = TestClient(app).post(
        "/retrieval", json={"query": "ART-6.2", "rerank": rerank}
    )

    assert response.status_code == 200
    payload = response.json()
    assert {chunk["chunk_id"] for chunk in payload["chunks"]} == {str(match.chunk_id)}
    assert payload["channels"] == {}
    assert payload["graph_status"] == "partial_coverage"
    assert reranked == (["ART-6.2"] if rerank else [])


class RecordingConversationService:
    def __init__(self, exists=True):
        self.exists_value = exists
        self.agent = SimpleNamespace(
            context=SimpleNamespace(
                verification_status="not_required", verified_claims=[]
            )
        )
        self.exists_thread = None
        self.agent_thread = None
        self.messages = []

    def exists(self, conversation_id):
        self.exists_thread = threading.get_ident()
        return self.exists_value

    def add_message_with_agent(self, conversation_id, content):
        self.agent_thread = threading.get_ident()  # deve essere un thread del pool
        now = datetime.now(UTC)

        def msg(role, text):
            return ConversationMessage(
                id=uuid4(),
                conversation_id=conversation_id,
                role=role,
                content=text,
                resources=[],
                created_at=now,
            )

        user = msg("user", content)
        assistant = msg("assistant", "risposta")
        assistant.verification_status = "grounding_failed"
        self.messages = [user, assistant]
        return user, assistant

    def get(self, conversation_id):
        return Conversation(
            id=conversation_id,
            created_at=datetime.now(UTC),
            messages=self.messages,
        )


class RecordingDocumentService:
    def __init__(self):
        self.inserted = []
        self.insert_thread = None
        self.loop_thread = None

    async def to_domain_document(self, file):
        self.loop_thread = threading.get_ident()
        if file is None:
            return None
        from app.models.document import Document

        return Document(name=file.filename, content=await file.read(), uploaded_at=None)

    def insert(self, document):
        self.insert_thread = threading.get_ident()
        self.inserted.append(document.name)


def _client(conversation_service, document_service):
    app = FastAPI()
    app.include_router(conversations.router, prefix="/conversations")
    app.dependency_overrides[get_conversation_repository] = lambda: SimpleNamespace(
        get=conversation_service.get
    )
    app.dependency_overrides[get_conversation_service] = lambda: conversation_service
    app.dependency_overrides[get_document_service] = lambda: document_service
    return TestClient(app)


@pytest.mark.parametrize(
    ("method", "path", "status", "body"),
    [
        ("POST", "", 201, "conversation"),
        ("POST", "?collection_id={scope}", 201, "conversation"),
        ("GET", "", 200, "list"),
        ("GET", "?collection_id={scope}", 200, "list"),
        ("GET", "/{id}", 200, "conversation"),
        ("GET", "/{missing}", 404, "missing"),
        ("DELETE", "/{id}", 200, "deleted"),
        ("DELETE", "/{missing}", 200, "not_deleted"),
    ],
)
def test_conversation_crud_works_without_loading_models(method, path, status, body):
    scope = uuid4() if "{scope}" in path else None
    saved = Conversation(id=uuid4(), created_at=datetime.now(UTC), collection_id=scope)
    missing_id = uuid4()
    scope_calls = []

    def create(collection_id=None):
        scope_calls.append(collection_id)
        return saved

    def get_all(collection_id=None):
        scope_calls.append(collection_id)
        return [saved]

    def resolve_scope(collection_id: UUID | None = None):
        return collection_id

    repository = SimpleNamespace(
        create=create,
        get_all=get_all,
        get=lambda conversation_id: saved if conversation_id == saved.id else None,
        delete=lambda conversation_id: conversation_id == saved.id,
    )

    def fail_if_model_is_needed():
        raise AssertionError("Conversation CRUD must not load RAG models")

    app = FastAPI()
    app.include_router(conversations.router, prefix="/conversations")
    app.dependency_overrides[get_conversation_repository] = lambda: repository
    # Scope resolution uses its own DB session, independently of the repository.
    app.dependency_overrides[get_collection_scope] = resolve_scope
    app.dependency_overrides[get_embedding_service] = fail_if_model_is_needed
    app.dependency_overrides[get_reranker_service] = fail_if_model_is_needed

    response = TestClient(app).request(
        method,
        "/conversations" + path.format(id=saved.id, missing=missing_id, scope=scope),
    )

    assert response.status_code == status
    assert (
        response.json()
        == {
            "conversation": saved.model_dump(mode="json"),
            "list": [saved.model_dump(mode="json")],
            "missing": {"detail": "Conversation not found"},
            "deleted": True,
            "not_deleted": False,
        }[body]
    )
    if not path.startswith("/"):
        assert scope_calls == [scope]


def test_history_paginates_summaries_without_loading_full_conversations():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    scope = uuid4()
    latest, older, unrelated = (UUID(int=index) for index in (3, 2, 1))
    timestamp = datetime(2026, 11, 20, tzinfo=UTC)
    with engine.begin() as connection:
        ConversationModel.__table__.create(connection)
        ConversationMessageModel.__table__.create(connection)
        connection.execute(
            insert(ConversationModel.__table__),
            [
                {"id": latest, "created_at": timestamp, "collection_id": scope},
                {"id": older, "created_at": timestamp, "collection_id": scope},
                {"id": unrelated, "created_at": timestamp, "collection_id": None},
            ],
        )
        connection.execute(
            insert(ConversationMessageModel.__table__),
            [
                {
                    "id": UUID(int=index),
                    "conversation_id": latest,
                    "role": role,
                    "content": content,
                    "created_at": timestamp,
                }
                for index, role, content in [
                    (1, "user", "Prima domanda"),
                    (2, "assistant", "Prima risposta"),
                    (3, "user", "Seconda domanda"),
                    (4, "assistant", "Ultima risposta " + "x" * 240),
                ]
            ],
        )

    history_queries = []

    @event.listens_for(engine, "before_cursor_execute")
    def record_query(conn, cursor, statement, params, context, executemany):
        history_queries.append(statement)

    app = FastAPI()
    app.include_router(conversations.router, prefix="/conversations")

    def repository():
        with Session(engine) as session:
            yield PostgresConversationRepository(session)

    def resolve_scope(collection_id: UUID | None = None):
        return collection_id

    app.dependency_overrides[get_conversation_repository] = repository
    app.dependency_overrides[get_collection_scope] = resolve_scope
    with TestClient(app) as client:
        path = "/conversations/history"
        params = {"collection_id": str(scope), "limit": 1}
        response = client.get(path, params=params)
        assert response.status_code == 200
        first = response.json()
        assert first["items"] == [
            {
                "id": str(latest),
                "collection_id": str(scope),
                "created_at": "2026-11-20T00:00:00",
                "title": "Prima domanda",
                "preview": "Ultima risposta " + "x" * 224,
            }
        ]
        assert first["next_cursor"]
        response = client.get(path, params={**params, "cursor": first["next_cursor"]})
        assert response.status_code == 200
        second = response.json()
        assert [item["id"] for item in second["items"]] == [str(older)]
        assert second["items"][0]["title"] is None
        assert second["items"][0]["preview"] == ""
        assert second["next_cursor"] is None
        assert client.get(path, params={"cursor": "malformed"}).status_code == 422

    assert len(history_queries) == 2
    assert all("conversation_message_chunks" not in query for query in history_queries)
    assert all(
        "conversation_message_tool_traces" not in query for query in history_queries
    )
    engine.dispose()


def test_blocking_work_runs_off_the_event_loop():
    conversation_service, document_service = (
        RecordingConversationService(),
        RecordingDocumentService(),
    )
    client = _client(conversation_service, document_service)

    path = f"/conversations/{uuid4()}"
    response = client.post(
        f"{path}/messages",
        data={"query": "ciao"},
        files={"file": ("doc.pdf", b"%PDF-1.4 fake", "application/pdf")},
    )

    assert response.status_code == 200
    assert response.json()["assistant_message"]["content"] == "risposta"
    assert response.json()["verification_status"] == "grounding_failed"
    assert (
        client.get(path).json()["messages"][1]["verification_status"]
        == "grounding_failed"
    )
    assert document_service.inserted == ["doc.pdf"]
    assert conversation_service.agent_thread != document_service.loop_thread
    assert document_service.insert_thread != document_service.loop_thread
    assert conversation_service.exists_thread != document_service.loop_thread


def test_unknown_conversation_returns_404_before_ingesting_the_file():
    document_service = RecordingDocumentService()
    client = _client(RecordingConversationService(exists=False), document_service)

    response = client.post(
        f"/conversations/{uuid4()}/messages",
        data={"query": "ciao"},
        files={"file": ("doc.pdf", b"%PDF-1.4 fake", "application/pdf")},
    )

    assert response.status_code == 404
    assert document_service.inserted == []
