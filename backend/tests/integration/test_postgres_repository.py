# pgvector è reale in queste prove. Gli embedding sintetici rendono prevedibile l'ordine
# dei risultati e consentono di verificare le citazioni dopo una reindicizzazione.

"""Test di integrazione contro un VERO Postgres con pgvector.

Si attivano solo se è impostata TEST_DATABASE_URL, ad esempio:
  TEST_DATABASE_URL=postgresql+psycopg://agentic_rag:agentic_rag@localhost:5432/agentic_rag_test
Usa un database di prova, NON quello con i tuoi documenti: i test creano e
cancellano righe.
"""

import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, delete, text
from sqlalchemy.orm import Session

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    DATABASE_URL is None, reason="TEST_DATABASE_URL non impostata"
)

if DATABASE_URL:
    from app.database import initialize_db  # noqa: F401  (register ORM models)
    from app.database.base import Base
    from app.models.document import (
        Document,
        DocumentChunk,
        DocumentPage,
        DocumentSourceSpan,
    )
    from app.repositories.document.postgres import PostgresDocumentRepository

DIM = 768


def _vector(*hot: int) -> list[float]:
    v = [0.0] * DIM
    for i in hot:
        v[i] = 1.0
    return v


@pytest.fixture()
def session():
    engine = create_engine(DATABASE_URL)
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
        session.rollback()
        session.execute(text("DELETE FROM documents"))
        session.execute(text("DELETE FROM agent_settings"))
        session.commit()
    engine.dispose()


def _insert(repo, name, pages, *, collection_id=None):
    document = Document(
        name=name, content=b"%PDF", uploaded_at=None, collection_id=collection_id
    )
    page_models, chunk_models = [], []
    for number, (page_text, vector) in enumerate(pages, start=1):
        page = DocumentPage(document_id=document.id, page_number=number, text=page_text)
        page_models.append(page)
        chunk_models.append(
            DocumentChunk(
                id=None,
                page_id=page.id,
                chunk_index=0,
                text=page_text,
                embedding=vector,
            )
        )
    return repo.insert(document, page_models, chunk_models), page_models


def test_search_uses_only_the_configured_vector_space(session):
    from app.database.document import DocumentModel

    model = "jina-ai/jina-embeddings-v5-text-small"
    repository = PostgresDocumentRepository(session, embedding_model=model, scoped=True)
    legacy, _ = _insert(
        PostgresDocumentRepository(session), "legacy.pdf", [("shared term", _vector(0))]
    )
    other, _ = _insert(
        PostgresDocumentRepository(session, embedding_model="other-model"),
        "other.pdf",
        [("shared term", _vector(0))],
    )
    current, _ = _insert(repository, "current.pdf", [("shared term", _vector(0, 1))])

    assert session.get(DocumentModel, current.id).embedding_model == model
    assert [chunk.document_id for chunk in repository.search(_vector(0), 1, 0)] == [
        current.id
    ]
    assert [vector.document_id for vector in repository.get_all_vector()] == [
        current.id
    ]
    assert {chunk.document_id for chunk in repository.search_lexical("shared", 10)} == {
        legacy.id,
        other.id,
        current.id,
    }


def test_reembedding_updates_only_the_selected_scope_and_preserves_citations(session):
    from sqlalchemy import select

    from app.database.collection import CollectionModel
    from app.database.conversation import (
        ConversationMessageChunkModel,
        ConversationMessageModel,
        ConversationModel,
    )
    from app.database.document import DocumentChunkModel, DocumentModel
    from app.database.reembed import reembed_collection

    collection = CollectionModel(id=uuid4(), name="Selected")
    session.add(collection)
    session.commit()
    collection_id = collection.id
    old = PostgresDocumentRepository(session)
    model = "jina-ai/jina-embeddings-v5-text-small"
    current = PostgresDocumentRepository(session, embedding_model=model)
    outside, _ = _insert(old, "outside.pdf", [("Outside", _vector(0))])
    matching, _ = _insert(
        current,
        "current.pdf",
        [("Current", _vector(2))],
        collection_id=collection_id,
    )
    document = Document(
        name="old.pdf", content=b"%PDF", uploaded_at=None, collection_id=collection_id
    )
    page = DocumentPage(document_id=document.id, page_number=1, text="Existing leaf")
    parent_id, leaf_id = uuid4(), uuid4()
    old.insert(
        document,
        [page],
        [
            DocumentChunk(
                id=parent_id,
                page_id=page.id,
                chunk_index=0,
                text="Parent",
                embedding=None,
            ),
            DocumentChunk(
                id=leaf_id,
                page_id=page.id,
                chunk_index=1,
                text=page.text,
                embedding=_vector(0),
                parent_id=parent_id,
            ),
        ],
    )
    conversation = ConversationModel(
        collection_id=collection_id,
        messages=[
            ConversationMessageModel(
                role="assistant",
                content="Answer",
                chunk_links=[
                    ConversationMessageChunkModel(chunk_id=leaf_id, score=1.0)
                ],
            )
        ],
    )
    session.add(conversation)
    session.commit()
    message_id = conversation.messages[0].id
    session.rollback()

    class Embedder:
        def embed_many(self, texts):
            assert texts == ["Existing leaf"]
            return [_vector(1)]

    def run():
        return reembed_collection(
            session.get_bind(),
            Embedder(),
            collection_id=collection_id,
            embedding_model=model,
            batch_size=1,
        )

    assert run() == 1
    assert run() == 0
    with Session(session.get_bind()) as reader:
        versions = dict(
            reader.execute(
                select(DocumentModel.id, DocumentModel.embedding_model)
            ).all()
        )
        assert versions[document.id] == model
        assert versions[matching.id] == model
        assert versions[outside.id] is None
        leaf = reader.get(DocumentChunkModel, leaf_id)
        assert list(leaf.embedding) == _vector(1)
        assert leaf.page_id == page.id and leaf.parent_id == parent_id
        assert reader.get(DocumentChunkModel, parent_id).embedding is None
        assert (
            reader.get(ConversationMessageChunkModel, (message_id, leaf_id)).score == 1
        )


def test_reembedding_does_not_publish_an_incomplete_document(session):
    from app.database.document import DocumentModel
    from app.database.reembed import reembed_collection

    repo = PostgresDocumentRepository(session)
    document, _ = _insert(
        repo, "a.pdf", [("First", _vector(0)), ("Second", _vector(0))]
    )

    class Embedder:
        batches = 0

        def embed_many(self, texts):
            self.batches += 1
            if self.batches == 2:
                raise RuntimeError("Embedding provider unavailable")
            return [_vector(1)]

    with pytest.raises(RuntimeError, match="provider unavailable"):
        reembed_collection(
            session.get_bind(),
            Embedder(),
            collection_id=None,
            embedding_model="new-model",
            batch_size=1,
        )

    assert session.get(DocumentModel, document.id).embedding_model is None
    assert [list(row.vector) for row in repo.get_all_vector()] == [_vector(0)] * 2


def test_reembedding_does_not_publish_vectors_for_changed_text(session):
    from sqlalchemy import update

    from app.database.document import DocumentChunkModel, DocumentModel
    from app.database.reembed import reembed_collection

    repo = PostgresDocumentRepository(session)
    document, (page,) = _insert(repo, "a.pdf", [("Original", _vector(0))])
    engine = session.get_bind()

    class Embedder:
        def embed_many(self, texts):
            assert texts == ["Original"]
            assert engine.pool.checkedout() == 0
            with Session(engine) as editor, editor.begin():
                editor.execute(
                    update(DocumentChunkModel)
                    .where(DocumentChunkModel.page_id == page.id)
                    .values(text="Changed")
                )
            return [_vector(1)]

    with pytest.raises(RuntimeError, match="changed"):
        reembed_collection(
            engine,
            Embedder(),
            collection_id=None,
            embedding_model="new-model",
            batch_size=1,
        )

    assert session.get(DocumentModel, document.id).embedding_model is None
    assert list(repo.get_all_vector()[0].vector) == _vector(0)


def test_document_graph_replacement_and_cascade(session):
    from rdflib import Graph, Literal, URIRef
    from rdflib.compare import isomorphic

    from app.knowledge_graph.repository import GraphRepository

    documents = PostgresDocumentRepository(session)
    document, _ = _insert(documents, "contratto.pdf", [])
    another, _ = _insert(documents, "manuale.pdf", [])
    graphs = GraphRepository(session)
    node = URIRef("urn:test:entity")
    predicate = URIRef("urn:test:label")
    original = Graph().add((node, predicate, Literal("originale")))
    replacement = Graph().add((node, predicate, Literal("aggiornato")))
    graphs.replace(document.id, original)
    graphs.replace(another.id, original)
    graphs.replace(document.id, replacement)
    graphs.replace(document.id, replacement)
    session.commit()

    with Session(session.get_bind()) as reader:
        persisted = GraphRepository(reader)
        assert isomorphic(persisted.get(document.id), replacement)
        assert isomorphic(persisted.get(another.id), original)
        documents.delete(document.id)
        assert persisted.get(document.id) is None
        assert isomorphic(persisted.get(another.id), original)


def test_indexes_existing_pdf_chunks_with_structured_extractor(session):
    from unittest.mock import Mock

    from rdflib import RDF

    from app.knowledge_graph.extraction import KnowledgeExtractor
    from app.knowledge_graph.indexing import index_document
    from app.knowledge_graph.rdf import KG
    from app.knowledge_graph.repository import GraphRepository

    quote = "The brake is part of the bicycle."
    documents = PostgresDocumentRepository(session)
    document, _ = _insert(documents, "manuale.pdf", [(quote, _vector(0))])
    extractor = Mock()
    extractor.invoke.return_value = {
        "entities": [
            {"id": "a", "name": "Brake", "kind": "Concept", "quote": quote},
            {"id": "b", "name": "Bicycle", "kind": "Concept", "quote": quote},
        ],
        "relations": [
            {"subject": "a", "predicate": "partOf", "object": "b", "quote": quote}
        ],
    }
    index_document(session.get_bind(), KnowledgeExtractor(extractor), document.id)

    graph = GraphRepository(session).get(document.id)
    (statement,) = graph.subjects(RDF.type, KG.Relation)
    assert graph.value(statement, RDF.predicate) == KG.partOf

    from app.database.graph_checkpoint import DocumentGraphExtractionCheckpointModel
    from app.database.knowledge_graph import GraphIndexAttemptModel
    from app.knowledge_graph.graph_retrieval import GraphRetrieval

    engine = session.get_bind()
    retrieval = GraphRetrieval(engine, max_bytes=100_000, hops=2)
    chunks, status = retrieval.retrieve("What parts does the bicycle have?", 3)
    assert status is None
    assert [(chunk.document_id, chunk.text) for chunk in chunks] == [
        (document.id, quote)
    ]
    assert session.get(GraphIndexAttemptModel, document.id).status == "ready"

    # Force replacement work while preserving the published graph and vectors.
    # Otherwise the validated checkpoint correctly avoids another provider call.
    session.execute(
        delete(DocumentGraphExtractionCheckpointModel).where(
            DocumentGraphExtractionCheckpointModel.document_id == document.id
        )
    )
    session.commit()
    extractor.invoke.side_effect = TimeoutError("simulated gateway timeout")
    with pytest.raises(TimeoutError):
        index_document(engine, KnowledgeExtractor(extractor), document.id)
    session.expire_all()
    assert session.get(GraphIndexAttemptModel, document.id).status == "failed"
    assert GraphRepository(session).get(document.id) is not None
    assert GraphRetrieval(engine, max_bytes=1, hops=2).retrieve("bicycle", 3) == (
        [],
        "corpus_limit",
    )


def test_upload_indexes_pdf_and_exposes_graph_and_hybrid_retrieval(
    session, monkeypatch
):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.dependencies.auth import require_user
    from app.dependencies.chunking import get_chunking_service
    from app.dependencies.database import get_engine
    from app.dependencies.retrieval import (
        get_query_embedding_factory,
        get_retrieval_service,
        get_scoped_document_repository,
    )
    from app.knowledge_graph.extraction import KnowledgeExtractor
    from app.knowledge_graph.indexing import index_document
    from app.main import app
    from app.models.retrieval import RetrievalMode
    from app.services.chunking import ChunkingService
    from benchmarks.graph_rag import synthetic_pdf

    engine = session.get_bind()
    quote = "The Nimbus Pad is part of the Nimbus Brake."
    model = Mock()
    model.invoke.return_value = {
        "entities": [
            {"id": "a", "name": "Nimbus Pad", "kind": "Entity", "quote": quote},
            {"id": "b", "name": "Nimbus Brake", "kind": "Entity", "quote": quote},
        ],
        "relations": [
            {"subject": "a", "predicate": "partOf", "object": "b", "quote": quote}
        ],
    }
    embedding = SimpleNamespace(
        embed=lambda _: _vector(0), embed_many=lambda texts: [_vector(0) for _ in texts]
    )
    settings = get_settings().model_copy(
        update={
            "graph_auto_index": True,
            "graph_retrieval_max_bytes": 100_000,
            "graph_retrieval_hops": 2,
            "embedding_model": "jina-ai/jina-embeddings-v5-text-small",
            "retrieval_lexical": False,
            "retrieval_rerank_after_fusion": False,
        }
    )
    for dependency, provider in {
        get_engine: lambda: engine,
        require_user: lambda: "test",
        get_settings: lambda: settings,
        get_chunking_service: lambda: ChunkingService(embedding, tokenizer=str.split),
        get_query_embedding_factory: lambda: lambda: embedding,
    }.items():
        monkeypatch.setitem(app.dependency_overrides, dependency, provider)

    with TestClient(app) as client:
        collection_id = client.post(
            "/collections", json={"name": "Brake manuals"}
        ).json()["id"]
        upload = client.post(
            f"/collections/{collection_id}/documents",
            files=[("files", ("brake.pdf", synthetic_pdf([quote]), "application/pdf"))],
            headers={"Accept": "application/x-ndjson"},
        )
        assert upload.status_code == 200
        import json

        document = json.loads(upload.text)["document"]["document_id"]
        # Upload durably queues KG work; exercise the worker's index operation deterministically.
        from uuid import UUID

        index_document(engine, KnowledgeExtractor(model), UUID(document))
        status = client.get(f"/knowledge-graph/documents/{document}").json()
        assert status["status"] == "ready" and status["snapshot_available"]
        assert (
            client.get(
                "/knowledge-graph/stats", params={"collection_id": collection_id}
            ).json()["indexed_documents"]
            == 1
        )

        query = "What parts does the Nimbus Brake have?"
        for mode, channels in [("graph", ["graph"]), ("hybrid", ["vector", "graph"])]:
            saved = client.put("/agent-settings", json={"retrieval_mode": mode})
            assert saved.status_code == 200
            found = client.post(
                "/retrieval",
                params={"collection_id": collection_id},
                json={"query": query},
            )
            assert found.status_code == 200
            result = found.json()
            (chunk,) = result["chunks"]
            assert result["retrieval_mode"] == mode
            assert result["effective_mode"] == mode
            assert result["channels"][chunk["chunk_id"]] == channels
            assert chunk["source_spans"][0]["text"] == quote
            with Session(engine) as control_session:
                scope = UUID(collection_id)
                repository = get_scoped_document_repository(
                    scope,
                    control_session,
                    PostgresDocumentRepository(
                        control_session, embedding_model=settings.embedding_model
                    ),
                )
                control = get_retrieval_service(
                    repository, engine, settings, lambda: embedding, lambda: None, scope
                ).retrieve_mode(query, RetrievalMode(mode))
                assert result["chunks"] == [
                    hit.model_dump(mode="json") for hit in control.chunks
                ]


def test_new_agent_settings_schema_defaults_mode_and_rejects_invalid_mode(session):
    from sqlalchemy.exc import IntegrityError

    session.execute(
        text(
            "INSERT INTO agent_settings (singleton, active_agent) VALUES (true, 'langchain')"
        )
    )
    assert session.execute(
        text("SELECT active_agent, retrieval_mode FROM agent_settings")
    ).one() == ("langchain", "vector")

    with pytest.raises(IntegrityError), session.begin_nested():
        session.execute(
            text("UPDATE agent_settings SET retrieval_mode = 'unsupported'")
        )


def test_list_documents_returns_names_and_page_counts_without_content(session):
    repo = PostgresDocumentRepository(session)
    _insert(
        repo,
        "contratto.pdf",
        [("p1", _vector(0)), ("p2", _vector(1)), ("p3", _vector(2))],
    )
    _insert(repo, "manuale.pdf", [("solo pagina", _vector(3))])

    documents = {d.name: d.page_count for d in repo.list_documents()}

    assert documents == {"contratto.pdf": 3, "manuale.pdf": 1}


def test_list_documents_includes_documents_without_pages(session):
    repo = PostgresDocumentRepository(session)
    repo.insert(Document(name="vuoto.pdf", content=b"x", uploaded_at=None), [], [])

    assert [(d.name, d.page_count) for d in repo.list_documents()] == [("vuoto.pdf", 0)]


def test_get_page_details_joins_document_name_and_page_number(session):
    repo = PostgresDocumentRepository(session)
    _, pages = _insert(
        repo, "contratto.pdf", [("testo uno", _vector(0)), ("testo due", _vector(1))]
    )

    details = repo.get_page_details(pages[1].id)

    assert details is not None
    assert (details.document_name, details.page_number, details.text) == (
        "contratto.pdf",
        2,
        "testo due",
    )
    assert repo.get_page_details(uuid4()) is None


def test_search_still_works_and_hnsw_index_is_usable(session):
    repo = PostgresDocumentRepository(session)
    _insert(repo, "a.pdf", [("vicino", _vector(0)), ("lontano", _vector(5))])

    results = repo.search(_vector(0), top_k=5, score_threshold=0.5)
    assert [c.text for c in results] == ["vicino"]

    index_names = {
        row[0]
        for row in session.execute(
            text("SELECT indexname FROM pg_indexes WHERE tablename = 'document_chunks'")
        )
    }
    assert "ix_document_chunks_embedding_hnsw" in index_names

    session.execute(text("SET LOCAL enable_seqscan = off"))
    plan = "\n".join(
        row[0]
        for row in session.execute(
            text(
                "EXPLAIN SELECT id FROM document_chunks "
                "ORDER BY embedding <=> CAST(:v AS vector) LIMIT 5"
            ),
            {"v": str(_vector(0))},
        )
    )
    assert "ix_document_chunks_embedding_hnsw" in plan


def test_lexical_search_scopes_exact_codes_and_preserves_leaf_spans(session):
    from app.models.collection import CollectionCreate
    from app.repositories.collection import CollectionRepository
    from app.services.collection import CollectionService

    collections = CollectionService(CollectionRepository(session))
    scoped_id, foreign_id = [
        collections.create(CollectionCreate(name=f"FTS {uuid4()}")).id for _ in range(2)
    ]
    first, second, foreign, parent = [UUID(int=i) for i in range(1, 5)]
    local_repo = PostgresDocumentRepository(
        session, collection_id=scoped_id, scoped=True
    )
    foreign_repo = PostgresDocumentRepository(
        session, collection_id=foreign_id, scoped=True
    )
    stored = {}
    try:
        for repo, entries in (
            (
                local_repo,
                [
                    (second, "ART-6.2 beta", _vector(0)),
                    (first, "ART-6.2 alpha", _vector(0)),
                    (uuid4(), "ART-6.20", _vector(0)),
                    (uuid4(), "ART 6.2", _vector(0)),
                    (uuid4(), "ART-6", _vector(0)),
                    (parent, "ART-6.2 ART-6.2", None),
                ],
            ),
            (foreign_repo, [(foreign, "ART-6.2 ART-6.2", _vector(0))]),
        ):
            for chunk_id, phrase, embedding in entries:
                document = Document(
                    name=f"{chunk_id}.pdf",
                    content=b"%PDF",
                    uploaded_at=None,
                    collection_id=repo.collection_id,
                )
                page = DocumentPage(document_id=document.id, page_number=1, text=phrase)
                span = DocumentSourceSpan(
                    page_id=page.id,
                    page_number=1,
                    start_offset=0,
                    end_offset=len(phrase),
                    text=phrase,
                )
                chunk = DocumentChunk(
                    id=chunk_id,
                    page_id=page.id,
                    chunk_index=0,
                    text=phrase,
                    embedding=embedding,
                    source_spans=[span],
                )
                stored[chunk_id] = chunk
                repo.insert(document, [page], [chunk], commit=False)

        assert local_repo.search_lexical(" ", top_k=10) == []
        assert local_repo.search_lexical("!!!", top_k=10) == []
        results = local_repo.search_lexical("ART-6.2", top_k=2)
        assert [
            chunk.chunk_id
            for chunk in local_repo.search_lexical(
                "Quale requisito corrisponde al codice ART-6.2?", top_k=2
            )
        ] == [first, second]
        assert local_repo.search_lexical("ART-6.2 -ART-6.2", top_k=2) == []
        assert [chunk.chunk_id for chunk in results] == [first, second]
        assert [
            chunk.chunk_id for chunk in local_repo.search_lexical("ART-6.2", top_k=10)
        ] == [first, second]
        assert [
            chunk.chunk_id for chunk in foreign_repo.search_lexical("ART-6.2", top_k=2)
        ] == [foreign]
        for hit in results:
            assert hit.text == stored[hit.chunk_id].text
            assert hit.source_spans == stored[hit.chunk_id].source_spans
            assert hit.parent_id is None

        session.execute(text("SET LOCAL enable_seqscan = off"))
        plan = "\n".join(
            session.scalars(
                text("""
                    EXPLAIN SELECT id FROM document_chunks
                    WHERE embedding IS NOT NULL
                      AND to_tsvector('simple', text)
                          @@ websearch_to_tsquery('simple', :query)
                    """),
                {"query": "ART-6.2"},
            )
        )
        assert "ix_document_chunks_text_fts" in plan
    finally:
        session.rollback()
        for collection_id in (scoped_id, foreign_id):
            collections.delete(collection_id)


def test_search_and_parent_lookup_preserve_cross_page_source_spans(session):
    repo = PostgresDocumentRepository(session)
    document = Document(name="manuale.pdf", content=b"%PDF", uploaded_at=None)
    first_page = DocumentPage(
        document_id=document.id, page_number=4, text="A. Caffè ☕ alla"
    )
    next_page = DocumentPage(
        document_id=document.id, page_number=5, text="mattina. Altro testo."
    )
    parent_id = uuid4()
    spans = [
        DocumentSourceSpan(
            page_id=first_page.id,
            page_number=4,
            start_offset=3,
            end_offset=len(first_page.text),
            text="Caffè ☕ alla",
        ),
        DocumentSourceSpan(
            page_id=next_page.id,
            page_number=5,
            start_offset=0,
            end_offset=len("mattina."),
            text="mattina.",
        ),
    ]
    first_chunk = DocumentChunk(
        id=None,
        page_id=first_page.id,
        chunk_index=0,
        text="Caffè ☕ alla mattina.",
        embedding=_vector(0),
        parent_id=parent_id,
        source_spans=spans,
    )
    sibling = DocumentChunk(
        id=None,
        page_id=next_page.id,
        chunk_index=0,
        text="Altro testo.",
        embedding=_vector(1),
        parent_id=parent_id,
        source_spans=[
            DocumentSourceSpan(
                page_id=next_page.id,
                page_number=5,
                start_offset=len("mattina. "),
                end_offset=len(next_page.text),
                text="Altro testo.",
            ),
        ],
    )
    parent = DocumentChunk(
        id=parent_id,
        page_id=first_page.id,
        chunk_index=1,
        text=f"{first_page.text} {next_page.text}",
        embedding=None,
        source_spans=[
            DocumentSourceSpan(
                page_id=page.id,
                page_number=page.page_number,
                start_offset=0,
                end_offset=len(page.text),
                text=page.text,
            )
            for page in [first_page, next_page]
        ],
    )
    repo.insert(document, [first_page, next_page], [first_chunk, sibling, parent])

    (hit,) = repo.search(_vector(0), top_k=5, score_threshold=0.5)
    assert hit.parent_id == parent_id
    assert hit.source_spans == spans
    stored = repo.get_document_chunk(hit.chunk_id)
    assert stored is not None and stored.source_spans == spans
    parents = repo.get_parent_chunks([parent_id, hit.chunk_id, uuid4()])
    assert set(parents) == {parent_id}
    assert parents[parent_id].text == parent.text
    assert parents[parent_id].score == 0.0
    assert parents[parent_id].source_spans == parent.source_spans
    assert len(repo.get_all_vector()) == 2
    assert repo.delete(document.id)
    assert repo.get_document_chunk(parent_id) is None
    assert repo.get_document_chunk(hit.chunk_id) is None


def test_mismatched_source_span_rolls_back_upload(session):
    repo = PostgresDocumentRepository(session)
    document = Document(name="manuale.pdf", content=b"%PDF", uploaded_at=None)
    page = DocumentPage(document_id=document.id, page_number=1, text="testo")
    chunk = DocumentChunk(
        id=None,
        page_id=page.id,
        chunk_index=0,
        text="falso",
        embedding=_vector(0),
        source_spans=[
            DocumentSourceSpan(
                page_id=page.id,
                page_number=1,
                start_offset=0,
                end_offset=5,
                text="falso",
            ),
        ],
    )

    with pytest.raises(ValueError, match="must match the indexed page"):
        repo.insert(document, [page], [chunk])

    assert repo.get(document.id) is None
