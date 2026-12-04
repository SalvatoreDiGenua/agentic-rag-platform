# Gli arresti vengono iniettati durante l'elaborazione di un PDF per osservare ripresa
# dopo interruzione, nuovo tentativo dopo errore e annullamento.

"""Real large-PDF interruption, failed-job retry and independent cancellation."""

import argparse
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from uuid import uuid4

from sqlalchemy import create_engine, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.document import DocumentModel
from app.database.ingestion import DocumentIngestionJob
from app.database.initialize_db import Base
from app.repositories.ingestion import IngestionRepository
from app.services.ingestion import IngestionJobRunner, IngestionProcessor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    args = parser.parse_args()
    if not (make_url(args.database_url).database or "").startswith("usability_"):
        raise SystemExit("An isolated usability_* database is required.")
    admin = create_engine(args.database_url)
    schema = "recovery_" + uuid4().hex
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(args.database_url).execution_options(
        schema_translate_map={None: schema}
    )
    Base.metadata.create_all(engine)
    settings = get_settings().model_copy(update={"graph_auto_index": False})
    repository = IngestionRepository(engine, settings=settings)
    path = Path("data/ai_act/08_digital_omnibus_regolamento_ue_2026_1744_IT.pdf")
    source = path.read_bytes()
    job = repository.enqueue(
        filename=path.name, content=source, idempotency_key=uuid4()
    )
    stop = Event()

    class InterruptAfterPage(IngestionProcessor):
        def prepare(self, claim, progress, check):
            def observed(stage, done, total):
                progress(stage, done, total)
                if stage == "extracting" and done >= 1:
                    stop.set()
                    check()

            return super().prepare(claim, observed, check)

    started = time.perf_counter()
    IngestionJobRunner(
        engine,
        settings=settings,
        processor_factory=lambda: InterruptAfterPage(settings),
    ).run_once(stop)
    assert repository.get(job.id).status == "processing"
    with Session(engine) as session, session.begin():
        assert session.get(DocumentModel, job.id) is None
        session.execute(
            update(DocumentIngestionJob)
            .where(DocumentIngestionJob.id == job.id)
            .values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
        )

    class FailAfterExtraction(IngestionProcessor):
        def prepare(self, claim, progress, check):
            def observed(stage, done, total):
                progress(stage, done, total)
                if stage == "chunking":
                    raise RuntimeError("Injected pre-chunk failure")

            return super().prepare(claim, observed, check)

    IngestionJobRunner(
        engine,
        settings=settings,
        processor_factory=lambda: FailAfterExtraction(settings),
    ).run_once()
    failed = repository.get(job.id)
    assert failed.status == "failed" and failed.retryable and failed.attempts == 2
    retried = repository.retry(job.id)
    assert retried.revision != failed.revision and retried.attempts == 0
    assert repository.retry(job.id).revision == retried.revision
    IngestionJobRunner(engine, settings=settings).run_once()
    ready = repository.get(job.id)
    assert ready.status == "ready" and ready.document_id == job.id
    with Session(engine) as session:
        assert session.get(DocumentModel, job.id) is not None
        assert session.get(DocumentIngestionJob, job.id).source is None

    cancelled = repository.enqueue(
        filename=path.name, content=source, idempotency_key=uuid4()
    )

    class CancelAfterPage(IngestionProcessor):
        def prepare(self, claim, progress, check):
            def observed(stage, done, total):
                progress(stage, done, total)
                if stage == "extracting" and done >= 1:
                    repository.cancel(claim.id)
                    check()

            return super().prepare(claim, observed, check)

    IngestionJobRunner(
        engine, settings=settings, processor_factory=lambda: CancelAfterPage(settings)
    ).run_once()
    assert repository.get(cancelled.id).status == "cancelled"
    with Session(engine) as session:
        assert session.get(DocumentModel, cancelled.id) is None
        assert session.get(DocumentIngestionJob, cancelled.id).source is None
        assert len(session.scalars(select(DocumentModel)).all()) == 1
    result = {
        "filename": path.name,
        "real_embeddings": True,
        "interrupted_before_publication": True,
        "expired_lease_reclaimed": True,
        "failed_source_retained_and_retried": True,
        "repeated_retry_idempotent": True,
        "one_document_published": True,
        "cancelled_sibling_not_published": True,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
    Path("../docs/audits/2026-11-12-ingestion-recovery.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
