# Le prove usano PostgreSQL per verificare idempotenza, passaggio del lease e rollback
# quando il worker perde il diritto di pubblicare durante l'ingestione.

"""Durable ingestion checks: only the explicitly isolated test PostgreSQL is allowed."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, event, select, text
from sqlalchemy.orm import Session

from app.database import initialize_db  # noqa: F401
from app.database.base import Base
from app.database.collection import CollectionJobModel, CollectionModel
from app.database.document import DocumentModel
from app.models.document import Document, DocumentChunk, DocumentPage

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="isolated TEST_DATABASE_URL not set")


@pytest.fixture
def repository():
    from app.database.ingestion import DocumentIngestionJob
    from app.repositories.ingestion import IngestionRepository

    assert URL in (
        "postgresql+psycopg://usability_test:usability_local_test@127.0.0.1:55434/usability_ingestion_test",
        "postgresql+psycopg://usability_test:usability_local_test@host.docker.internal:55434/usability_ingestion_test",
    )
    engine = create_engine(URL)
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)
    # Delete only this fixture's identifiers, never reset a schema/table/database.
    repo = IngestionRepository(engine)
    identifiers = []
    original_enqueue = repo.enqueue

    def enqueue(*args, **kwargs):
        result = original_enqueue(*args, **kwargs)
        identifiers.append(result.id)
        return result

    repo.enqueue = enqueue
    yield repo
    with Session(engine) as session, session.begin():
        session.execute(
            delete(DocumentIngestionJob).where(DocumentIngestionJob.id.in_(identifiers))
        )
        session.execute(delete(DocumentModel).where(DocumentModel.id.in_(identifiers)))
    engine.dispose()


def enqueue(repo, key=None, **kwargs):
    return repo.enqueue(
        filename="fixture.pdf",
        content=b"%PDF-fixture",
        idempotency_key=key or uuid4(),
        **kwargs,
    )


def prepared(claim):
    doc = Document(
        id=claim.id,
        name=claim.filename,
        content=claim.source,
        collection_id=claim.collection_id,
        uploaded_at=None,
    )
    page = DocumentPage(document_id=doc.id, page_number=1, text="Searchable source.")
    chunk = DocumentChunk(
        id=uuid4(),
        page_id=page.id,
        chunk_index=0,
        text=page.text,
        embedding=[1.0] + [0.0] * 767,
    )
    return doc, [page], [chunk]


def test_idempotency_concurrency_conflict_and_null_document_fk(repository):
    from app.repositories.ingestion import IngestionConflict

    key = uuid4()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: enqueue(repository, key), range(2)))
    assert results[0].id == results[1].id
    assert results[0].document_id is None
    with pytest.raises(IngestionConflict):
        repository.enqueue(
            filename="other.pdf", content=b"%PDF-fixture", idempotency_key=key
        )


def test_cancel_retry_and_lease_takeover_fence(repository):
    from app.database.ingestion import DocumentIngestionJob
    from app.repositories.ingestion import IngestionConflict

    queued = enqueue(repository)
    first = repository.claim()
    assert first.id == queued.id
    assert repository.claim() is None
    with Session(repository.engine) as session, session.begin():
        session.get(DocumentIngestionJob, queued.id).lease_until = datetime.now(
            UTC
        ) - timedelta(seconds=1)
    newer = repository.claim()
    assert newer.id == queued.id and newer.lease_token != first.lease_token
    assert not repository.progress(first, "embedding", 1, 1)
    assert not repository.publish(first, *prepared(first))
    cancelled = repository.cancel(queued.id)
    assert cancelled.status == "cancelled"
    assert repository.cancel(queued.id).revision == cancelled.revision
    assert not repository.publish(newer, *prepared(newer))
    with pytest.raises(IngestionConflict):
        repository.retry(queued.id)


def test_transient_retry_publication_atomicity_and_ready_cancel(repository):
    from app.database.ingestion import DocumentIngestionJob

    key = uuid4()
    queued = enqueue(repository, key)
    claim = repository.claim()
    assert repository.fail(
        claim,
        error_code="embedding_unavailable",
        error="Embedding temporarily unavailable.",
        transient=True,
    )
    assert repository.get(queued.id).status == "pending"
    with Session(repository.engine) as session, session.begin():
        session.get(DocumentIngestionJob, queued.id).available_at = datetime.now(
            UTC
        ) - timedelta(seconds=1)
    newer = repository.claim()
    doc, pages, chunks = prepared(newer)
    chunks[0].page_id = uuid4()  # A failed publication must roll back every write.
    with pytest.raises(ValueError):
        repository.publish(newer, doc, pages, chunks)
    with Session(repository.engine) as session:
        assert session.get(DocumentModel, queued.id) is None
    assert repository.get(queued.id).status == "processing"
    assert repository.publish(newer, *prepared(newer))
    ready = repository.get(queued.id)
    assert ready.document_id == queued.id and ready.status == "ready"
    assert repository.cancel(queued.id).status == "ready"
    assert not repository.publish(newer, *prepared(newer))
    assert enqueue(repository, key).id == queued.id


def test_publication_stamps_the_configured_embedding_model(repository):
    model = "jina-ai/jina-embeddings-v5-text-small"
    repository.settings = SimpleNamespace(embedding_model=model)
    queued = enqueue(repository)
    claim = repository.claim()

    assert repository.publish(claim, *prepared(claim))

    with Session(repository.engine) as session:
        assert session.get(DocumentModel, queued.id).embedding_model == model


def test_retry_admission_no_mutation_and_source_expiry(repository):
    from app.database.ingestion import DocumentIngestionJob
    from app.repositories.ingestion import IngestionCapacity, IngestionConflict

    queued = enqueue(repository)
    claim = repository.claim()
    repository.fail(
        claim,
        error_code="internal_error",
        error="Processing failed.",
        transient=False,
        retain_source=True,
    )
    failed = repository.get(queued.id)
    repository.settings = SimpleNamespace(
        ingestion_max_active_jobs=1, ingestion_max_retained_bytes=209715200
    )
    second = enqueue(repository)
    with pytest.raises(IngestionCapacity):
        repository.retry(queued.id)
    assert repository.get(queued.id).revision == failed.revision
    repository.cancel(second.id)
    active = repository.retry(queued.id)
    assert active.attempts == 0 and active.revision != failed.revision
    assert repository.retry(queued.id).revision == active.revision
    repository.cancel(active.id)
    third = enqueue(repository)
    third_claim = repository.claim()
    repository.fail(
        third_claim,
        error_code="internal_error",
        error="Processing failed.",
        transient=False,
        retain_source=True,
    )
    with Session(repository.engine) as session, session.begin():
        session.get(DocumentIngestionJob, third.id).source_expires_at = datetime.now(
            UTC
        ) - timedelta(seconds=1)
    assert not repository.get(third.id).retryable
    with pytest.raises(IngestionConflict, match="upload"):
        repository.retry(third.id)
    repository.cleanup()
    with Session(repository.engine) as session:
        assert session.get(DocumentIngestionJob, third.id).source is None


def test_scope_listing_and_deleted_collection_cannot_publish(repository):
    from app.repositories.ingestion import IngestionConflict

    with Session(repository.engine) as session, session.begin():
        collection = CollectionModel(name="ingestion fixture", description=None)
        session.add(collection)
        session.flush()
        collection_id = collection.id
    scoped = enqueue(repository, collection_id=collection_id)
    independent = enqueue(repository)
    assert [j.id for j in repository.list(collection_id)] == [scoped.id]
    assert independent.id in [j.id for j in repository.list(None)]
    with pytest.raises(IngestionConflict):
        repository.get(scoped.id, collection_id=None)
    claim = repository.claim()
    assert claim.id == scoped.id
    with Session(repository.engine) as session, session.begin():
        session.delete(session.get(CollectionModel, collection_id))
    assert not repository.publish(claim, *prepared(claim))


def test_worker_releases_connections_and_cancel_stops_next_batch(repository):
    from app.services.ingestion import IngestionJobRunner

    job = enqueue(repository)
    checked_out = set()
    event.listen(
        repository.engine,
        "checkout",
        lambda connection, *_: checked_out.add(id(connection)),
    )
    event.listen(
        repository.engine,
        "checkin",
        lambda connection, *_: checked_out.discard(id(connection)),
    )

    class Processor:
        def prepare(self, claim, progress, check):
            assert not checked_out
            check()
            progress("extracting", 1, 1)
            assert not checked_out
            repository.cancel(job.id)
            check()
            raise AssertionError("cancelled preparation continued")

    runner = IngestionJobRunner(
        repository.engine, processor_factory=lambda: Processor()
    )
    assert runner.run_once()
    assert repository.get(job.id).status == "cancelled"
    with Session(repository.engine) as session:
        assert session.get(DocumentModel, job.id) is None


def test_claim_capacity_is_global_and_interrupted_attempts_are_bounded(repository):
    from app.database.ingestion import DocumentIngestionJob

    first, second = enqueue(repository), enqueue(repository)
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(lambda _: repository.claim(), range(2)))
    assert sum(claim is not None for claim in claims) == 1
    claim = next(claim for claim in claims if claim is not None)
    assert claim.id == first.id
    for _ in range(2):
        with Session(repository.engine) as session, session.begin():
            session.get(DocumentIngestionJob, first.id).lease_until = datetime.now(
                UTC
            ) - timedelta(seconds=1)
        claim = repository.claim()
    assert repository.get(first.id).attempts == 3
    with Session(repository.engine) as session, session.begin():
        session.get(DocumentIngestionJob, first.id).lease_until = datetime.now(
            UTC
        ) - timedelta(seconds=1)
    assert repository.claim() is None
    assert repository.get(first.id).status == "failed"
    assert repository.claim().id == second.id


def test_retained_byte_cap_and_terminal_pruning_preserve_documents(repository):
    from app.database.ingestion import DocumentIngestionJob
    from app.repositories.ingestion import IngestionCapacity

    key = uuid4()
    job = enqueue(repository, key)
    repository.settings = SimpleNamespace(
        ingestion_max_active_jobs=20, ingestion_max_retained_bytes=len(b"%PDF-fixture")
    )
    assert (
        enqueue(repository, key).id == job.id
    )  # Existing identity bypasses new admission.
    with pytest.raises(IngestionCapacity):
        enqueue(repository)
    claim = repository.claim()
    assert repository.publish(claim, *prepared(claim))
    second = enqueue(repository)
    repository.cancel(second.id)
    with Session(repository.engine) as session, session.begin():
        session.get(DocumentIngestionJob, job.id).terminal_at = datetime.now(
            UTC
        ) - timedelta(days=8)
    repository.cleanup()
    with Session(repository.engine) as session:
        assert session.get(DocumentIngestionJob, job.id) is None
        assert session.get(DocumentModel, job.id) is not None


def test_final_transaction_rolls_back_collection_enqueue_and_obeys_stop(repository):
    from threading import Event

    with Session(repository.engine) as session, session.begin():
        collection = CollectionModel(name="atomic ingestion fixture", description=None)
        session.add(collection)
        session.flush()
        identifier = collection.id
    try:
        job = enqueue(repository, collection_id=identifier)
        claim = repository.claim()
        doc, pages, chunks = prepared(claim)
        chunks[0].page_id = uuid4()
        with pytest.raises(ValueError):
            repository.publish(claim, doc, pages, chunks)
        with Session(repository.engine) as session:
            assert (
                session.scalar(
                    select(CollectionJobModel.id).where(
                        CollectionJobModel.collection_id == identifier
                    )
                )
                is None
            )
            assert session.get(CollectionModel, identifier).metadata_status == "idle"
        stop = Event()
        stop.set()
        assert not repository.publish(claim, *prepared(claim), stop_event=stop)
        assert repository.publish(claim, *prepared(claim))
        with Session(repository.engine) as session:
            assert (
                session.scalar(
                    select(CollectionJobModel.id).where(
                        CollectionJobModel.collection_id == identifier
                    )
                )
                is not None
            )
            assert session.get(DocumentModel, job.id) is not None
        with Session(repository.engine) as session, session.begin():
            # A caller-owned repository insert is invisible until its owner commits.
            from app.repositories.document.postgres import PostgresDocumentRepository

            other = Document(name="uncommitted.pdf", content=b"%PDF-", uploaded_at=None)
            PostgresDocumentRepository(session).insert(other, [], [], commit=False)
            with Session(repository.engine) as observer:
                assert observer.get(DocumentModel, other.id) is None
            session.rollback()
    finally:
        with Session(repository.engine) as session, session.begin():
            session.delete(session.get(CollectionModel, identifier))


def test_active_jobs_remain_discoverable_after_many_newer_terminal_jobs(repository):
    active = enqueue(repository)
    for _ in range(52):
        repository.cancel(enqueue(repository).id)
    jobs = repository.list()
    assert len(jobs) == 50
    assert jobs[0].id == active.id
    assert all(job.status == "cancelled" for job in jobs[1:])


def test_real_pipeline_stage_boundaries_have_no_checked_out_connection(
    repository, monkeypatch
):
    from unittest.mock import Mock

    from tokenizers import Tokenizer, models, pre_tokenizers

    from app.database.ingestion import DocumentIngestionJob
    from app.services.ingestion import IngestionJobRunner

    job = enqueue(repository)
    checked_out = set()
    event.listen(
        repository.engine,
        "checkout",
        lambda connection, *_: checked_out.add(id(connection)),
    )
    event.listen(
        repository.engine,
        "checkin",
        lambda connection, *_: checked_out.discard(id(connection)),
    )
    stages = []
    runner = IngestionJobRunner(
        repository.engine, settings=SimpleNamespace(ingestion_embedding_batch_size=1)
    )
    original_progress = runner.repository.progress

    def progress(claim, stage, done, total):
        assert not checked_out
        stages.append((stage, done, total))
        result = original_progress(claim, stage, done, total)
        assert not checked_out
        return result

    runner.repository.progress = progress

    def extract_page(page):
        assert not checked_out
        return page

    class Embedder:
        vector_size = 768

        def embed_many(self, texts):
            assert not checked_out
            return [[1.0] + [0.0] * 767 for _ in texts]

    reader = Mock(pages=["First source sentence.", "", "Last source sentence."])
    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    monkeypatch.setattr("app.services.pdf_extractor.PdfReader", lambda _: reader)
    monkeypatch.setattr("app.services.pdf_extractor._extract_page_text", extract_page)
    monkeypatch.setattr(
        "app.services.embedding.get_embedding_service", lambda: Embedder()
    )
    monkeypatch.setattr(
        "app.services.ingestion.get_embedding_tokenizer", lambda: tokenizer
    )
    assert runner.run_once()
    assert repository.get(job.id).status == "ready"
    assert ("extracting", 2, 3) in stages  # Blank physical pages count.
    assert list(dict.fromkeys(stage for stage, *_ in stages)) == [
        "extracting",
        "chunking",
        "embedding",
        "persisting",
    ]
    assert stages[-1] == ("persisting", 0, None)
    with Session(repository.engine) as session:
        assert session.get(DocumentIngestionJob, job.id).source is None


@pytest.mark.parametrize(
    "kind, expected",
    [
        ("capacity", "document_capacity_exceeded"),
        ("invalid", "invalid_pdf"),
        ("empty", "no_indexable_text"),
    ],
)
def test_permanent_failures_clear_source_and_never_publish(repository, kind, expected):
    from app.database.ingestion import DocumentIngestionJob
    from app.errors import (
        DocumentCapacityError,
        InvalidDocumentError,
        NoIndexableTextError,
    )
    from app.services.ingestion import IngestionJobRunner

    job = enqueue(repository)
    error_type = {
        "capacity": DocumentCapacityError,
        "invalid": InvalidDocumentError,
        "empty": NoIndexableTextError,
    }[kind]

    class Processor:
        def prepare(self, *_):
            raise error_type("Known invalid input.")

    runner = IngestionJobRunner(
        repository.engine, processor_factory=lambda: Processor()
    )
    runner.run_once()
    failed = repository.get(job.id)
    assert (
        failed.status == "failed"
        and failed.error_code == expected
        and not failed.retryable
    )
    with Session(repository.engine) as session:
        assert session.get(DocumentIngestionJob, job.id).source is None
        assert session.get(DocumentModel, job.id) is None


def test_lease_expiry_during_publication_rolls_back_document_and_queue(
    repository, monkeypatch
):
    from app.repositories.document.postgres import PostgresDocumentRepository

    job = enqueue(repository)
    claim = repository.claim()
    original = PostgresDocumentRepository.insert

    # Il lease scade dopo l'inserimento, quando solo il rollback della stessa
    # transazione può evitare una pubblicazione parziale.
    def expire_after_insert(self, *args, **kwargs):
        document = original(self, *args, **kwargs)
        repository.clock = lambda: datetime.now(UTC) + timedelta(seconds=121)
        return document

    monkeypatch.setattr(PostgresDocumentRepository, "insert", expire_after_insert)
    with pytest.raises(InterruptedError):
        repository.publish(claim, *prepared(claim))
    with Session(repository.engine) as session:
        assert session.get(DocumentModel, job.id) is None
    assert repository.get(job.id).status == "processing"
