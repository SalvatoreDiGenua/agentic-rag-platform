# Le prove attraversano sia la coda sia i dati applicativi per verificare l'effetto di
# una nuova consegna sul worker precedente e sulla pubblicazione dei risultati.

"""Application queue integration, isolated from the running database."""

import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.integration.test_ingestion_integration import prepared
from tests.integration.test_procrastinate_adoption import (
    queue_database as queue_database,  # noqa: PLC0414 - shared isolated fixture
)
from tests.integration.test_procrastinate_adoption import run_async

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="isolated database required"
)


def domain_tables(engine, schema):
    from app.database.initialize_db import Base

    with engine.begin() as connection:
        connection.execute(
            text("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        )
        Base.metadata.create_all(
            connection.execution_options(schema_translate_map={None: schema})
        )


def test_collection_continuation_keeps_failure_budget(queue_database):
    from app.database.collection import CollectionJobModel, CollectionModel
    from app.jobs import build_worker, dispatch
    from app.knowledge_graph.checkpoints import GraphContinuation
    from app.services.collection_jobs import CollectionJobRunner

    engine, schema = queue_database
    domain_tables(engine, schema)
    with Session(engine) as session, session.begin():
        collection = CollectionModel(name="continuation")
        session.add(collection)
        session.flush()
        row = CollectionJobModel(collection_id=collection.id, kind="reindex")
        session.add(row)
        session.flush()
        job_id = row.id
    calls = []

    def reindex(*args):
        calls.append(True)
        if len(calls) == 1:
            raise GraphContinuation()

    app = build_worker(
        engine,
        schema=schema,
        collection_factory=lambda stop: CollectionJobRunner(
            engine, stop_event=stop, reindexer=reindex
        ),
    )

    async def drain():
        async with app.open_async():
            await app.run_worker_async(
                queues=["default"], wait=False, install_signal_handlers=False
            )

    for expected in ["pending", "ready"]:
        assert dispatch(engine, schema=schema) == 1
        run_async(drain())
        with Session(engine) as session:
            row = session.get(CollectionJobModel, job_id)
            assert row.status == expected
            assert row.attempts == (0 if expected == "pending" else 1)
    assert len(calls) == 2


def test_worker_metadata_respects_manual_fields(queue_database):
    from app.database.collection import CollectionJobModel, CollectionModel
    from app.database.document import DocumentModel, DocumentPageModel
    from app.jobs import build_worker, dispatch
    from app.models.collection import CollectionMetadata
    from app.services.collection_jobs import CollectionJobRunner

    engine, schema = queue_database
    domain_tables(engine, schema)
    with Session(engine) as session, session.begin():
        collection = CollectionModel(name="manual name", manual_fields=["name"])
        session.add(collection)
        session.flush()
        document = DocumentModel(
            id=uuid4(),
            name="source.pdf",
            content=b"%PDF-fixture",
            collection_id=collection.id,
        )
        session.add(document)
        session.flush()
        session.add(
            DocumentPageModel(
                id=uuid4(),
                document_id=document.id,
                page_number=1,
                text="Verified source content sufficiently long for bounded metadata sampling.",
            )
        )
        session.add(CollectionJobModel(collection_id=collection.id, kind="metadata"))
        collection_id = collection.id
    app = build_worker(
        engine,
        schema=schema,
        collection_factory=lambda stop: CollectionJobRunner(
            engine,
            stop_event=stop,
            generator=lambda *_: CollectionMetadata(
                name="generated",
                description="verified description",
                keywords=["source"],
            ),
        ),
    )
    assert dispatch(engine, schema=schema) == 1

    async def drain():
        async with app.open_async():
            await app.run_worker_async(
                queues=["default"], wait=False, install_signal_handlers=False
            )

    run_async(drain())
    with Session(engine) as session:
        collection = session.get(CollectionModel, collection_id)
        assert collection.name == "manual name"
        assert collection.description == "verified description"
        assert collection.metadata_status == "ready"


def test_library_worker_publishes_ingestion_and_preserves_api_state(queue_database):
    from app.jobs import build_worker, dispatch
    from app.repositories.ingestion import IngestionRepository
    from app.services.ingestion import IngestionJobRunner

    engine, schema = queue_database
    domain_tables(engine, schema)
    repository = IngestionRepository(engine)
    job = repository.enqueue(
        filename="queue.pdf", content=b"%PDF-fixture", idempotency_key=uuid4()
    )
    app = build_worker(
        engine,
        schema=schema,
        ingestion_factory=lambda stop: IngestionJobRunner(
            engine,
            settings=SimpleNamespace(),
            processor_factory=lambda: SimpleNamespace(
                prepare=lambda claim, progress, check: prepared(claim)
            ),
        ),
    )
    assert dispatch(engine, schema=schema) == 1
    assert dispatch(engine, schema=schema) == 0

    async def drain():
        async with app.open_async():
            await app.run_worker_async(wait=False, install_signal_handlers=False)

    run_async(drain())
    assert repository.get(job.id).status == "ready"
    assert repository.get(job.id).document_id == job.id
    with Session(engine) as session:
        assert (
            session.scalar(
                text(
                    "SELECT status::text FROM procrastinate_jobs WHERE task_name='rag.ingest'"
                )
            )
            == "succeeded"
        )


def test_recovery_revokes_old_domain_publisher_before_redelivery(queue_database):
    from app.database.collection import CollectionJobModel, CollectionModel
    from app.jobs import build_worker, dispatch, execution_token, recover
    from app.knowledge_graph.checkpoints import (
        GraphJobFence,
        GraphWorkStopped,
        check_job,
    )
    from app.services.collection_jobs import CollectionJobRunner

    engine, schema = queue_database
    domain_tables(engine, schema)
    with Session(engine) as session, session.begin():
        collection = CollectionModel(name="recovery")
        session.add(collection)
        session.flush()
        row = CollectionJobModel(collection_id=collection.id, kind="reindex")
        session.add(row)
        session.flush()
        collection_id, job_id, revision = collection.id, row.id, row.revision
    assert dispatch(engine, schema=schema) == 1
    app = build_worker(engine, schema=schema)

    async def simulate_loss():
        async with app.open_async():
            worker = await app.job_manager.register_worker()
            queued = await app.job_manager.fetch_job(
                queues=["default"], worker_id=worker
            )
            claim = CollectionJobRunner(engine).claim(
                job_id=job_id,
                revision=revision,
                execution_token=execution_token(queued),
            )
            fence = GraphJobFence(claim.id, claim.revision, claim.lease_token)
            with Session(engine) as session:
                check_job(session, fence, collection_id)
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE procrastinate_workers SET last_heartbeat=now()-interval '121 seconds' WHERE id=:id"
                    ),
                    {"id": worker},
                )
            # Do not enqueue a competing delivery while the old library job owns it.
            assert dispatch(engine, schema=schema) == 0
            await recover(app, engine)
            with Session(engine) as session, pytest.raises(GraphWorkStopped):
                check_job(session, fence, collection_id)
            assert not CollectionJobRunner(engine).finish(claim)
            redelivery = await app.job_manager.fetch_job(
                queues=["default"], worker_id=worker
            )
            replacement = CollectionJobRunner(engine).claim(
                job_id=job_id,
                revision=revision,
                execution_token=execution_token(redelivery),
            )
            assert replacement.lease_token != claim.lease_token
            assert CollectionJobRunner(engine).finish(replacement)
            await app.job_manager.unregister_worker(worker)

    run_async(simulate_loss())
