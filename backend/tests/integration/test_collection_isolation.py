"""Real pgvector/RDF checks with overlapping vocabulary and adversarial UUIDs."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.agents.context import KnowledgeBaseContext
from app.agents.tools.read_page import read_document_page
from app.database import initialize_db  # noqa: F401
from app.database.base import Base
from app.database.collection import (
    CollectionJobModel,
    CollectionModel,
    CollectionOntologyModel,
)
from app.database.conversation import ConversationRoutingDecisionModel
from app.database.document import DocumentModel
from app.database.knowledge_graph import (
    DocumentKnowledgeGraphModel,
    GraphIndexAttemptModel,
)
from app.dependencies.scope import get_collection_scope
from app.knowledge_graph.graph_retrieval import GraphRetrieval
from app.knowledge_graph.rdf import (
    Entity,
    Evidence,
    Fact,
    Predicate,
    build_document_graph,
)
from app.knowledge_graph.repository import GraphRepository
from app.models.collection import CollectionCreate
from app.models.collection_routing import ConversationRoutingTrace
from app.models.conversation import ConversationMessage
from app.models.document import (
    Document,
    DocumentChunk,
    DocumentPage,
    DocumentSourceSpan,
)
from app.models.ontology import OntologySchema
from app.models.retrieval import RetrievalMode
from app.repositories.collection import CollectionRepository
from app.repositories.conversation.postgres import PostgresConversationRepository
from app.repositories.document.postgres import PostgresDocumentRepository
from app.services.collection import CollectionService
from app.services.retrieval import RetrievalService

DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture
def corpus():
    schema_name = "collection_isolation_" + uuid4().hex
    admin = create_engine(DATABASE_URL)
    with admin.begin() as connection:
        connection.execute(
            text("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        )
        connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
    engine = create_engine(
        DATABASE_URL,
        connect_args={"options": f"-csearch_path={schema_name},public"},
        execution_options={"schema_translate_map": {None: schema_name}},
    )
    Base.metadata.create_all(engine)
    identifiers = []
    with Session(engine) as session:
        service = CollectionService(CollectionRepository(session))
        a, b = [service.create(CollectionCreate(name=name)) for name in ("A", "B")]
        identifiers.extend([a.id, b.id])
        documents = []
        for collection, marker in ((a, "ALPHA"), (b, "BETA")):
            quote = f"Risk provider requires obligation {marker}."
            document = Document(
                collection_id=collection.id,
                name=f"{marker}.pdf",
                content=b"%PDF",
                uploaded_at=None,
            )
            page = DocumentPage(document_id=document.id, page_number=1, text=quote)
            span = DocumentSourceSpan(
                page_id=page.id,
                page_number=1,
                start_offset=0,
                end_offset=len(quote),
                text=quote,
            )
            chunk = DocumentChunk(
                id=uuid4(),
                page_id=page.id,
                chunk_index=0,
                text=quote,
                embedding=[1.0] + [0.0] * 767,
                source_spans=[span],
            )
            PostgresDocumentRepository(session).insert(document, [page], [chunk])
            graph = build_document_graph(
                document.id,
                [
                    (
                        Fact(
                            Entity("Risk provider"),
                            Predicate.REQUIRES,
                            Entity("obligation"),
                        ),
                        Evidence(document.id, chunk.id, span),
                    )
                ],
            )
            GraphRepository(session).replace(document.id, graph)
            session.commit()
            documents.append((document, page, chunk))
        yield engine, session, a, b, documents
        session.rollback()
        for identifier in identifiers:
            collection = session.get(CollectionModel, identifier)
            if collection is not None:
                session.delete(collection)
        session.commit()
    engine.dispose()
    with admin.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema_name}" CASCADE'))
    admin.dispose()


def test_routing_catalog_uses_only_nonempty_collections_and_independent_metadata(
    corpus,
):
    _, session, a, b, _ = corpus
    empty = CollectionModel(
        name="Empty collection", description="No uploaded documents"
    )
    independent = DocumentModel(
        id=uuid4(), name="AI Act independent.pdf", content=b"%PDF"
    )
    session.add_all([empty, independent])
    session.commit()
    try:
        candidates = CollectionRepository(session).routing_candidates()
        assert {c.collection_id for c in candidates} == {a.id, b.id, None}
        assert all(c.document_count == 1 for c in candidates)
        assert "AI Act independent.pdf" in next(
            c.description for c in candidates if c.collection_id is None
        )
        assert CollectionRepository(session).contains_documents(a.id)
        assert not CollectionRepository(session).contains_documents(empty.id)
    finally:
        session.delete(independent)
        session.delete(empty)
        session.commit()


def test_routing_trace_survives_reload_and_cascades_with_conversation(corpus):
    _, session, a, _, _ = corpus
    repository = PostgresConversationRepository(session)
    trace = ConversationRoutingTrace(
        mode="automatic",
        reason="La domanda cita AI Act.",
        model="fixture-router",
        elapsed_ms=12,
        candidate_ids=[a.id],
    )
    conversation = repository.create(a.id, routing=trace)
    identifier = conversation.id
    session.expire_all()
    restored = repository.get(identifier)
    assert restored.collection_id == a.id
    assert restored.routing == trace
    assert session.get(ConversationRoutingDecisionModel, identifier) is not None
    repository.delete(identifier)
    assert session.get(ConversationRoutingDecisionModel, identifier) is None


def test_legacy_conversations_keep_scope_without_routing_trace(corpus):
    _, session, a, _, _ = corpus
    repository = PostgresConversationRepository(session)
    conversation = repository.create(a.id)
    restored = repository.get(conversation.id)
    assert restored.collection_id == a.id
    assert restored.routing is None
    repository.delete(conversation.id)


@pytest.mark.parametrize("mode", list(RetrievalMode))
def test_all_retrieval_modes_exclude_overlapping_foreign_collection(corpus, mode):
    engine, session, a, _, documents = corpus
    repository = PostgresDocumentRepository(session, collection_id=a.id, scoped=True)
    service = RetrievalService(
        SimpleNamespace(embed=lambda _: [1.0] + [0.0] * 767),
        repository,
        graph_retrieval=GraphRetrieval(
            engine, max_bytes=100_000, hops=2, collection_id=a.id, scoped=True
        ),
    )
    outcome = service.retrieve_mode("What does Risk provider require?", mode, top_k=10)
    assert outcome.chunks
    assert {hit.document_id for hit in outcome.chunks} == {documents[0][0].id}
    assert all("BETA" not in hit.text for hit in outcome.chunks)
    assert outcome.effective_mode == mode


def test_foreign_document_page_chunk_and_parent_uuid_are_inaccessible(corpus):
    _, session, a, _, documents = corpus
    foreign, page, chunk = documents[1]
    repository = PostgresDocumentRepository(session, collection_id=a.id, scoped=True)
    assert repository.get(foreign.id) is None
    assert repository.get_document_page(page.id) is None
    assert repository.get_page_details(page.id) is None
    assert repository.get_document_chunk(chunk.id) is None
    assert repository.get_parent_chunks([chunk.id]) == {}
    assert repository.get_retrieved_chunks([chunk.id]) == {}
    assert not repository.delete(foreign.id)


def test_agent_page_reader_and_grounding_registry_cannot_resolve_foreign_uuids(corpus):
    _, session, a, _, documents = corpus
    repository = PostgresDocumentRepository(session, collection_id=a.id, scoped=True)
    retrieval = RetrievalService(
        SimpleNamespace(embed=lambda _: [1.0] + [0.0] * 767), repository
    )
    context = KnowledgeBaseContext(
        retrieval_service=retrieval,
        validation_service=SimpleNamespace(),
        collection_id=a.id,
    )
    own = repository.get_retrieved_chunks([documents[0][2].id])[documents[0][2].id]
    context.register([own])
    assert "BETA" not in read_document_page(str(documents[1][1].id), context)
    assert context.pages_read == {}
    resolved, invalid = context.resolve_evidence([str(documents[1][2].id)])
    assert invalid == [str(documents[1][2].id)]
    assert resolved == [own]


def test_conversation_scope_comes_from_database_and_cannot_be_switched(corpus):
    _, session, a, b, _ = corpus
    conversation = PostgresConversationRepository(session).create(a.id)
    request = Request(
        {
            "type": "http",
            "path_params": {"conversation_id": str(conversation.id)},
            "query_string": b"",
        }
    )
    assert get_collection_scope(request, None, session) == a.id
    conflict = Request(
        {
            "type": "http",
            "path_params": {"conversation_id": str(conversation.id)},
            "query_string": f"collection_id={b.id}".encode(),
        }
    )
    with pytest.raises(HTTPException) as error:
        get_collection_scope(conflict, b.id, session)
    assert error.value.status_code == 409
    session.rollback()


def test_independent_document_scope_excludes_every_collection(corpus):
    engine, session, _, _, _ = corpus
    repository = PostgresDocumentRepository(session, scoped=True)
    assert repository.search([1.0] + [0.0] * 767, 10, 0.5) == []
    assert repository.list_documents() == []
    assert GraphRetrieval(engine, max_bytes=100_000, hops=2, scoped=True).retrieve(
        "risk", 10
    ) == ([], "not_indexed")


def test_foreign_citation_cannot_be_persisted_to_conversation(corpus):
    _, session, a, _, documents = corpus
    conversations = PostgresConversationRepository(session)
    conversation = conversations.create(a.id)
    foreign_chunk = PostgresDocumentRepository(session).get_retrieved_chunks(
        [documents[1][2].id]
    )
    message = ConversationMessage(
        id=None,
        conversation_id=conversation.id,
        role="assistant",
        content="Unsupported",
        resources=list(foreign_chunk.values()),
        created_at=None,
    )
    with pytest.raises(ValueError, match="conversation collection"):
        conversations.add_message(conversation.id, message)
    assert conversations.get_messages(conversation.id) == []


def schema():
    return OntologySchema(
        domain_name="Risk rules",
        classes=[{"id": "RiskProvider", "label": "Risk provider"}],
    )


def test_approval_hides_incompatible_graph_and_hybrid_falls_back(corpus):
    engine, session, a, _, _ = corpus
    collections = CollectionService(CollectionRepository(session))
    proposal = collections.store_proposal(a.id, schema())
    session.commit()
    collections.approve(a.id, proposal.id)
    graphs = GraphRetrieval(
        engine, max_bytes=100_000, hops=2, collection_id=a.id, scoped=True
    )
    assert graphs.retrieve("Risk provider", 10) == ([], "graph_incompatible")
    service = RetrievalService(
        SimpleNamespace(embed=lambda _: [1.0] + [0.0] * 767),
        PostgresDocumentRepository(session, collection_id=a.id, scoped=True),
        graph_retrieval=graphs,
    )
    outcome = service.retrieve_mode("risk", RetrievalMode.HYBRID)
    assert outcome.effective_mode == RetrievalMode.VECTOR
    assert outcome.graph_status == "graph_incompatible"
    assert outcome.chunks


def test_concurrent_approvals_leave_exactly_one_active_version(corpus):
    engine, session, a, _, _ = corpus
    service = CollectionService(CollectionRepository(session))
    proposals = [service.store_proposal(a.id, schema()) for _ in range(2)]
    session.commit()
    ids = [proposal.id for proposal in proposals]
    session.rollback()

    def approve(identifier):
        with Session(engine) as worker:
            CollectionService(CollectionRepository(worker)).approve(a.id, identifier)

    with ThreadPoolExecutor(max_workers=2) as workers:
        list(workers.map(approve, ids))
    session.expire_all()
    versions = session.scalars(
        select(CollectionOntologyModel).where(
            CollectionOntologyModel.collection_id == a.id
        )
    ).all()
    approved = [row.id for row in versions if row.status == "approved"]
    assert len(approved) == 1
    assert session.get(CollectionModel, a.id).active_ontology_id == approved[0]


def test_collection_deletion_cascades_documents_graphs_conversations(corpus):
    _, session, a, b, documents = corpus
    conversations = PostgresConversationRepository(session)
    conversation = conversations.create(a.id)
    CollectionService(CollectionRepository(session)).delete(a.id)
    assert session.get(DocumentModel, documents[0][0].id) is None
    assert GraphRepository(session).get(documents[0][0].id) is None
    assert conversations.get(conversation.id) is None
    assert session.get(CollectionModel, b.id) is not None
    assert session.get(DocumentModel, documents[1][0].id) is not None


def test_manual_document_reindex_is_durable_and_invalidates_running_attempt(corpus):
    from app.api.knowledge_graph import reindex_document

    _, session, a, _, documents = corpus
    document_id = documents[0][0].id
    old_token = uuid4()
    session.add(
        GraphIndexAttemptModel(
            document_id=document_id,
            attempt_id=old_token,
            status="indexing",
            ontology_version="1",
            started_at=datetime.now(UTC),
        )
    )
    session.commit()
    reindex_document(document_id, session, a.id)
    session.expire_all()
    snapshot = session.get(DocumentKnowledgeGraphModel, document_id)
    attempt = session.get(GraphIndexAttemptModel, document_id)
    assert snapshot.ontology_version == "1"
    assert attempt.attempt_id != old_token and attempt.status == "queued"
    job = session.scalar(
        select(CollectionJobModel).where(
            CollectionJobModel.collection_id == a.id,
            CollectionJobModel.kind == "reindex",
        )
    )
    assert job.status == "pending"


def test_graph_statistics_and_loading_apply_combined_ontology_byte_budget(corpus):
    from app.api.knowledge_graph import graph_statistics
    from app.knowledge_graph.repository import GraphCorpusTooLarge

    _, session, a, _, documents = corpus
    service = CollectionService(CollectionRepository(session))
    proposal = service.store_proposal(a.id, schema())
    session.commit()
    service.approve(a.id, proposal.id)
    snapshot = session.get(DocumentKnowledgeGraphModel, documents[0][0].id)
    snapshot.ontology_version = str(proposal.id)
    session.commit()
    snapshot_bytes = len(snapshot.asserted_turtle.encode("utf-8"))
    ontology_bytes = len(proposal.turtle.encode("utf-8"))
    settings = SimpleNamespace(
        graph_retrieval_max_bytes=snapshot_bytes + 1, graph_retrieval_hops=2
    )
    statistics = graph_statistics(session, settings, a.id)
    assert statistics.serialized_bytes == snapshot_bytes + ontology_bytes
    assert not statistics.available
    with pytest.raises(GraphCorpusTooLarge):
        GraphRepository(session, collection_id=a.id, scoped=True).load_corpus(
            max_bytes=snapshot_bytes + 1
        )
