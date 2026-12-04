# Le prove distinguono il progresso intermedio, recuperabile dopo un'interruzione, dallo
# snapshot RDF che diventa visibile ai lettori dopo la pubblicazione.

"""Isolated schema tests; never point these at the application database."""

import os
from datetime import UTC, datetime, timedelta
from threading import Event
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.database import initialize_db  # noqa: F401
from app.database.base import Base
from app.database.collection import CollectionJobModel, CollectionModel
from app.database.document import DocumentChunkModel, DocumentModel, DocumentPageModel
from app.database.knowledge_graph import (
    DocumentKnowledgeGraphModel,
    GraphIndexAttemptModel,
)
from app.knowledge_graph.extraction import KnowledgeExtractor
from app.knowledge_graph.indexing import index_document, reindex_collection


@pytest.fixture
def graph_db():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    target = make_url(url)
    assert target.host in {"127.0.0.1", "host.docker.internal"}
    assert target.port == 55434 and target.database == "usability_graph_test"
    schema = "graph_" + uuid4().hex
    admin = create_engine(url)
    with admin.begin() as connection:
        connection.execute(
            text("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        )
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(
        url,
        connect_args={"options": f"-csearch_path={schema},public"},
        execution_options={"schema_translate_map": {None: schema}},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        collection = CollectionModel(id=uuid4(), name="Graph fixture")
        session.add(collection)
        session.flush()
        collection_id = collection.id
    try:
        yield engine, collection_id
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def add_document(engine, collection, count=1):
    document_id = uuid4()
    with Session(engine) as session, session.begin():
        session.add(
            DocumentModel(
                id=document_id,
                collection_id=collection,
                name="graph.pdf",
                content=b"%PDF",
            )
        )
        session.flush()
        for index in range(count):
            page = DocumentPageModel(
                id=uuid4(),
                document_id=document_id,
                page_number=index + 1,
                text=f"Concept {index}.",
            )
            session.add(page)
            session.flush()
            session.add(
                DocumentChunkModel(
                    id=uuid4(),
                    page_id=page.id,
                    chunk_index=0,
                    text=page.text,
                    embedding=[1.0] + [0.0] * 767,
                    source_spans=[],
                )
            )
    return document_id


def test_no_partial_rdf_and_resume_persists_progress(graph_db):
    from app.api.knowledge_graph import graph_index_status
    from app.knowledge_graph.checkpoints import GraphContinuation

    engine, collection = graph_db
    document = add_document(engine, collection, 3)
    calls = []

    def invoke(messages):
        calls.append(messages[-1][1])
        return {"entities": [], "relations": []}

    # L'orologio controllato fa scadere la finestra dopo il primo chunk senza attendere
    # il tempo reale.
    extractor = KnowledgeExtractor(Mock(invoke=invoke), slice_seconds=10)
    with (
        patch("app.knowledge_graph.extraction.monotonic", side_effect=[0, 0, 11]),
        pytest.raises(GraphContinuation),
    ):
        index_document(engine, extractor, document)
    with Session(engine) as session:
        assert session.get(DocumentKnowledgeGraphModel, document) is None
        status = graph_index_status(document, session, collection)
        assert (status.status, status.completed_chunks, status.total_chunks) == (
            "queued",
            1,
            3,
        )
    index_document(engine, extractor, document)
    assert len(calls) == 3
    with Session(engine) as session:
        assert graph_index_status(document, session, collection).status == "ready"


def test_alias_snapshot_can_restore_control_without_new_model_calls(graph_db):
    from app.knowledge_graph.rdf import KG, Entity

    engine, collection = graph_db
    document = add_document(engine, collection, count=2)
    name = "Autorità di Protezione Dati"
    declaration, statement = f"{name} (APD)", "APD usa Registro."
    with Session(engine) as session, session.begin():
        rows = session.execute(
            select(DocumentPageModel, DocumentChunkModel)
            .join(DocumentChunkModel)
            .where(DocumentPageModel.document_id == document)
            .order_by(DocumentPageModel.page_number)
        )
        for (page, chunk), quote in zip(rows, (declaration, statement), strict=True):
            page.text = chunk.text = quote

    provider = Mock()
    provider.invoke.side_effect = [
        {
            "entities": [
                {"id": "long", "name": name, "kind": "Entity", "quote": name},
                {"id": "short", "name": "APD", "kind": "Entity", "quote": declaration},
            ],
            "relations": [],
        },
        {
            "entities": [
                {"id": "short", "name": "APD", "kind": "Entity", "quote": "APD"},
                {
                    "id": "register",
                    "name": "Registro",
                    "kind": "Entity",
                    "quote": "Registro",
                },
            ],
            "relations": [
                {
                    "subject": "short",
                    "predicate": "uses",
                    "object": "register",
                    "quote": statement,
                }
            ],
        },
    ]
    extractor = KnowledgeExtractor(provider, resolve_document_acronyms=True)
    canonical = Entity(name, scope=document, collection_id=collection).uri
    short = Entity("APD", scope=document, collection_id=collection).uri
    register = Entity("Registro", scope=document, collection_id=collection).uri
    enriched = index_document(engine, extractor, document)
    assert (canonical, KG.uses, register) in enriched
    extractor.resolve_document_acronyms = False
    control = index_document(engine, extractor, document)
    assert provider.invoke.call_count == 2
    assert (short, KG.uses, register) in control
    assert (canonical, KG.uses, register) not in control


def test_model_change_restarts_partial_work_and_keeps_ready_graphs(graph_db):
    from app.knowledge_graph.checkpoints import GraphContinuation

    engine, collection = graph_db
    ready = add_document(engine, collection)
    partial = add_document(engine, collection, 2)

    def model_extractor(alias):
        model = Mock(model_name=alias)
        model.with_structured_output.return_value.invoke.return_value = {
            "entities": [],
            "relations": [],
        }
        extractor = KnowledgeExtractor.from_model(model)
        extractor.slice_seconds = 10
        return extractor

    first = model_extractor("test/graph-a")
    index_document(engine, first, ready)
    with (
        patch("app.knowledge_graph.extraction.monotonic", side_effect=[0, 0, 11]),
        pytest.raises(GraphContinuation),
    ):
        index_document(engine, first, partial)

    second = model_extractor("test/graph-b")
    assert reindex_collection(engine, collection, second) == [partial]
    assert second.model.with_structured_output.return_value.invoke.call_count == 2
    assert reindex_collection(engine, collection, second) == []

    with Session(engine) as session:
        assert session.get(DocumentKnowledgeGraphModel, ready) is not None
        assert session.get(DocumentKnowledgeGraphModel, partial) is not None


def test_failed_sibling_does_not_starve_four_slice_sibling(graph_db):
    from app.database.graph_checkpoint import DocumentGraphWorkModel
    from app.knowledge_graph.checkpoints import GraphCollectionFailed, GraphContinuation

    engine, collection = graph_db
    bad = add_document(engine, collection)
    good = add_document(engine, collection, 4)
    with Session(engine) as session, session.begin():
        page = session.scalar(
            select(DocumentPageModel).where(DocumentPageModel.document_id == bad)
        )
        page.text = "BAD"
        session.execute(
            update(DocumentChunkModel)
            .where(DocumentChunkModel.page_id == page.id)
            .values(text="BAD")
        )
    calls = []

    def invoke(messages):
        calls.append(messages[-1][1])
        if "BAD" in messages[-1][1]:
            raise TimeoutError("secret provider failure")
        return {"entities": [], "relations": []}

    extractor = KnowledgeExtractor(Mock(invoke=invoke), slice_seconds=10)
    for _ in range(3):
        ticks = iter(range(0, 1000, 6))
        with (
            patch(
                "app.knowledge_graph.extraction.monotonic",
                side_effect=lambda ticks=ticks: next(ticks),
            ),
            pytest.raises(GraphContinuation),
        ):
            reindex_collection(engine, collection, extractor)
    with pytest.raises(GraphCollectionFailed):
        reindex_collection(engine, collection, extractor)
    assert sum("BAD" in item for item in calls) == 3
    with Session(engine) as session:
        assert session.get(DocumentKnowledgeGraphModel, good) is not None
        assert session.get(DocumentGraphWorkModel, bad).failure_count == 3


def test_manual_retry_preserves_snapshot_cache_and_force_clears(graph_db):
    from app.api.knowledge_graph import graph_index_status, reindex_document
    from app.database.graph_checkpoint import DocumentGraphExtractionCheckpointModel

    engine, collection = graph_db
    document = add_document(engine, collection)
    extractor = KnowledgeExtractor(
        Mock(invoke=lambda _: {"entities": [], "relations": []})
    )
    index_document(engine, extractor, document)
    with Session(engine) as session:
        original = session.get(GraphIndexAttemptModel, document).attempt_id
        reindex_document(document, session, collection)
        session.expire_all()
        status = graph_index_status(document, session, collection)
        assert (
            status.snapshot_available
            and status.status == "queued"
            and status.attempt_id != original
        )
        assert (
            session.scalar(select(DocumentGraphExtractionCheckpointModel)) is not None
        )
    reindex_collection(engine, collection, extractor)
    with Session(engine) as session:
        reindex_document(document, session, collection, force=True)
        assert session.scalar(select(DocumentGraphExtractionCheckpointModel)) is None
        assert graph_index_status(document, session, collection).snapshot_available


def test_revoked_collection_lease_cannot_checkpoint_or_publish(graph_db):
    from app.database.graph_checkpoint import DocumentGraphExtractionCheckpointModel
    from app.knowledge_graph.checkpoints import GraphJobFence, GraphWorkStopped

    engine, collection = graph_db
    document = add_document(engine, collection, 2)
    job_id, revision, token = uuid4(), uuid4(), uuid4()
    with Session(engine) as session, session.begin():
        session.add(
            CollectionJobModel(
                id=job_id,
                collection_id=collection,
                kind="reindex",
                status="processing",
                revision=revision,
                lease_token=token,
                lease_until=datetime.now(UTC) + timedelta(minutes=2),
            )
        )

    def invoke(_):
        with Session(engine) as session, session.begin():
            session.execute(
                update(CollectionJobModel)
                .where(CollectionJobModel.id == job_id)
                .values(revision=uuid4(), lease_token=None)
            )
        return {"entities": [], "relations": []}

    extractor = KnowledgeExtractor(Mock(invoke=invoke))
    with pytest.raises(GraphWorkStopped):
        index_document(
            engine,
            extractor,
            document,
            job_fence=GraphJobFence(job_id, revision, token),
        )
    with Session(engine) as session:
        assert session.scalar(select(DocumentGraphExtractionCheckpointModel)) is None
        assert session.get(DocumentKnowledgeGraphModel, document) is None


def test_runner_continuations_do_not_consume_claim_budget_and_legacy_injection_works(
    graph_db,
):
    from app.knowledge_graph.checkpoints import GraphContinuation
    from app.repositories.collection import CollectionRepository
    from app.services.collection import CollectionService
    from app.services.collection_jobs import CollectionJobRunner

    engine, collection = graph_db
    with Session(engine) as session:
        CollectionService(CollectionRepository(session)).queue_reindex(collection)
    calls = []

    def legacy_reindexer(current_engine, current_collection):
        assert current_engine is engine and current_collection == collection
        calls.append(1)
        if len(calls) < 5:
            raise GraphContinuation()

    runner = CollectionJobRunner(engine, reindexer=legacy_reindexer)
    for _ in range(4):
        assert runner.run_once()
        with Session(engine) as session:
            job = session.scalar(select(CollectionJobModel))
            assert job.status == "pending" and job.attempts == 0
    assert runner.run_once()
    with Session(engine) as session:
        assert session.scalar(select(CollectionJobModel)).status == "ready"


def test_format_change_rebuilds_without_erasing_usable_snapshot_until_publish(graph_db):
    from app.api.knowledge_graph import graph_index_status
    from app.database.graph_checkpoint import (
        DocumentGraphExtractionCheckpointModel as Checkpoint,
    )
    from app.database.graph_checkpoint import (
        DocumentGraphWorkModel as Work,
    )
    from app.knowledge_graph.checkpoints import GraphContinuation

    engine, collection = graph_db
    document = add_document(engine, collection, 3)
    calls = []

    def invoke(_):
        calls.append(1)
        return {"entities": [], "relations": []}

    extractor = KnowledgeExtractor(Mock(invoke=invoke), slice_seconds=10)
    index_document(engine, extractor, document)
    with Session(engine) as session, session.begin():
        session.get(Work, document).extraction_format = 0
        session.execute(
            update(Checkpoint)
            .where(Checkpoint.document_id == document)
            .values(extraction_format=0)
        )
    with (
        patch("app.knowledge_graph.extraction.monotonic", side_effect=[0, 0, 11]),
        pytest.raises(GraphContinuation),
    ):
        reindex_collection(engine, collection, extractor)
    with Session(engine) as session:
        status = graph_index_status(document, session, collection)
        assert (
            status.snapshot_available
            and status.status == "queued"
            and status.completed_chunks == 1
        )
        assert (
            session.scalar(select(Checkpoint).where(Checkpoint.extraction_format == 0))
            is None
        )
    reindex_collection(engine, collection, extractor)
    assert len(calls) == 6


@pytest.mark.parametrize(
    "replacement_status", ["failed", "indexing", "queued", "stale"]
)
def test_compatible_snapshot_unfinished_replacement_remains_eligible(
    graph_db, replacement_status
):
    from app.database.graph_checkpoint import DocumentGraphWorkModel as Work

    engine, collection = graph_db
    document = add_document(engine, collection)
    calls = []
    extractor = KnowledgeExtractor(
        Mock(invoke=lambda _: calls.append(1) or {"entities": [], "relations": []})
    )
    index_document(engine, extractor, document)
    with Session(engine) as session, session.begin():
        session.get(GraphIndexAttemptModel, document).status = replacement_status
        session.get(Work, document).failure_count = 1
    assert reindex_collection(engine, collection, extractor) == [document]
    assert len(calls) == 1


def test_global_stop_during_provider_rejects_checkpoint_and_snapshot(graph_db):
    from app.database.graph_checkpoint import (
        DocumentGraphExtractionCheckpointModel as Checkpoint,
    )
    from app.knowledge_graph.checkpoints import GraphWorkStopped

    engine, collection = graph_db
    document = add_document(engine, collection)
    stop = Event()

    def invoke(_):
        stop.set()
        return {"entities": [], "relations": []}

    with pytest.raises(GraphWorkStopped):
        index_document(
            engine, KnowledgeExtractor(Mock(invoke=invoke)), document, stop_event=stop
        )
    with Session(engine) as session:
        assert session.scalar(select(Checkpoint)) is None
        assert session.get(DocumentKnowledgeGraphModel, document) is None


def test_independent_graph_status_declares_no_reindex_capability(graph_db):
    from app.api.knowledge_graph import graph_index_status

    engine, _ = graph_db
    document = add_document(engine, None)
    with Session(engine) as session:
        status = graph_index_status(document, session, None)
        assert not status.can_reindex and status.reindex_scope is None


def test_unexpected_document_failure_is_bounded_and_does_not_block_sibling(graph_db):
    from app.database.graph_checkpoint import DocumentGraphWorkModel as Work
    from app.knowledge_graph.checkpoints import GraphCollectionFailed, GraphContinuation

    engine, collection = graph_db
    bad = add_document(engine, collection)
    good = add_document(engine, collection)
    with Session(engine) as session, session.begin():
        page = session.scalar(
            select(DocumentPageModel).where(DocumentPageModel.document_id == bad)
        )
        page.text = "BAD"
        session.execute(
            update(DocumentChunkModel)
            .where(DocumentChunkModel.page_id == page.id)
            .values(text="BAD")
        )

    def invoke(messages):
        if "BAD" in messages[-1][1]:
            raise RuntimeError("secret provider text")
        return {"entities": [], "relations": []}

    extractor = KnowledgeExtractor(Mock(invoke=invoke))
    for _ in range(2):
        with pytest.raises(GraphContinuation):
            reindex_collection(engine, collection, extractor)
    with pytest.raises(GraphCollectionFailed):
        reindex_collection(engine, collection, extractor)
    with Session(engine) as session:
        assert session.get(Work, bad).failure_count == 3
        assert "secret" not in session.get(Work, bad).error
        assert session.get(DocumentKnowledgeGraphModel, good) is not None
