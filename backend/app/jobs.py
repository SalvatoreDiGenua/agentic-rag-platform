# Il worker usa Procrastinate per consegnare i job. Le tabelle applicative restano la
# fonte dello stato dei lavori.
"""Procrastinate delivery over the transactional domain-job outbox.

Domain rows remain authoritative for admission, progress, retries and publication
leases. API transactions need no connection to a second queue transaction.
Bootstrap may run separately after the API starts.
"""

import asyncio
import re
import signal
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

import procrastinate
from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy import or_, select, text, update
from sqlalchemy.orm import Session, load_only

from .config import get_settings
from .database import (
    initialize_db,  # noqa: F401 - register all ORM relationships in CLI workers
)
from .database.collection import CollectionJobModel
from .database.connection import get_engine
from .database.ingestion import DocumentIngestionJob

SCHEMA = "rag_jobs"
INGEST_TASK = "rag.ingest"
COLLECTION_TASK = "rag.collection"
TABLES = {
    INGEST_TASK: DocumentIngestionJob,
    COLLECTION_TASK: CollectionJobModel,
}
DISPATCH_LOCK = text("SELECT pg_try_advisory_xact_lock(719231249)")


def _namespace(connection, schema):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", schema):
        raise ValueError("Invalid queue schema.")
    connection.execute(text(f'SET LOCAL search_path = "{schema}", public'))


def install(engine, *, schema=SCHEMA):
    """Install the library-owned schema without changing application tables."""
    with engine.begin() as connection:
        _namespace(connection, schema)
        connection.execute(text("SELECT pg_advisory_xact_lock(719231248)"))
        exists = connection.scalar(
            text("SELECT to_regclass(:name)"), {"name": f"{schema}.procrastinate_jobs"}
        )
        if exists is None:
            connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
            connection.connection.driver_connection.execute(
                procrastinate.schema.SchemaManager.get_schema(), prepare=False
            )


def execution_token(job):
    # Il token varia a ogni tentativo, così un worker precedente può perdere il diritto
    # di pubblicare.
    return uuid5(NAMESPACE_URL, f"rag-queue:{job.id}:{job.attempts}")


def dispatch(engine, *, schema=SCHEMA, max_running=None):
    """Publish committed outbox rows only; duplicate scans never lose a revision."""
    if max_running is None:
        max_running = get_settings().ingestion_max_running
    producer = procrastinate.App(connector=procrastinate.SyncPsycopgConnector())
    count = 0
    now = datetime.now(UTC)
    # Un solo dispatcher alla volta confronta i job applicativi con quelli già consegnati.
    with Session(engine) as session, session.begin():
        if not session.scalar(DISPATCH_LOCK):
            return 0
        _namespace(session.connection(), schema)
        for task, model in TABLES.items():
            rows = session.scalars(
                select(model)
                .where(
                    text(
                        f"NOT EXISTS (SELECT 1 FROM procrastinate_jobs q WHERE q.queueing_lock = :task_key || {model.__tablename__}.id::text || ':' || {model.__tablename__}.revision::text AND q.status IN ('todo','doing'))"
                    )
                )
                .params(task_key=task + ":")
                .options(
                    load_only(
                        model.id,
                        model.revision,
                        model.collection_id,
                        model.available_at,
                    )
                )
                .where(
                    or_(
                        model.status == "pending",
                        (model.status == "processing") & (model.lease_until <= now),
                    )
                )
                .order_by(model.available_at, model.id)
                .limit(100)
            )
            for row in rows:
                identity = f"{task}:{row.id}:{row.revision}"
                lock = (
                    f"ingestion-slot:{row.id.int % max_running}"
                    if task == INGEST_TASK
                    else f"collection:{row.collection_id}"
                )
                # Il savepoint isola una consegna duplicata senza annullare il resto del lotto.
                try:
                    with session.begin_nested():
                        producer.configure_task(
                            task,
                            connection=session.connection().connection.driver_connection,
                            lock=lock,
                            queueing_lock=identity,
                            schedule_at=max(now, row.available_at),
                        ).defer(job_id=str(row.id), revision=str(row.revision))
                    count += 1
                except AlreadyEnqueued:
                    pass
    return count


async def recover(app, engine):
    """Revoke the old publisher BEFORE resetting library delivery, idempotently."""
    with engine.begin() as coordinator:
        if not coordinator.scalar(DISPATCH_LOCK):
            return
        await _recover(app, engine)


async def _recover(app, engine):
    for job in await app.job_manager.get_stalled_jobs(seconds_since_heartbeat=120):
        model = TABLES.get(job.task_name)
        if model is None:
            await app.job_manager.finish_job(
                job, status=procrastinate.jobs.Status.FAILED, delete_job=False
            )
            continue
        with Session(engine) as session, session.begin():
            session.execute(
                update(model)
                .where(
                    model.id == UUID(job.task_kwargs["job_id"]),
                    model.revision == UUID(job.task_kwargs["revision"]),
                    model.lease_token == execution_token(job),
                    model.status == "processing",
                )
                .values(
                    lease_token=None,
                    lease_until=datetime.now(UTC) - timedelta(seconds=1),
                )
            )
        # Riprogramma la consegna solo dopo che la revoca del vecchio token è stata
        # salvata.
        await app.job_manager.retry_job(job)


class AbortSignal:
    def __init__(self, context):
        self.context = context

    def is_set(self):
        return self.context.should_abort()


def build_worker(
    engine, *, schema=SCHEMA, ingestion_factory=None, collection_factory=None
):
    from .services.collection_jobs import CollectionJobRunner
    from .services.ingestion import IngestionJobRunner

    app = procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo=engine.url.set(drivername="postgresql").render_as_string(
                hide_password=False
            ),
            kwargs={"options": f"-csearch_path={schema},public"},
        )
    )

    def execute(context, job_id, revision, run_once, *args):
        options = {
            "job_id": UUID(job_id),
            "revision": UUID(revision),
            "execution_token": execution_token(context.job),
        }
        try:
            run_once(*args, **options)
        except Exception:  # noqa: BLE001 - sanitize task errors before library logging
            # Esclude dai log della coda il corpo delle risposte dei provider e i parametri SQL.
            raise RuntimeError("Background execution unavailable.") from None

    @app.task(name=INGEST_TASK, pass_context=True, retry=2)
    def ingest(context, *, job_id, revision):
        stop = AbortSignal(context)
        runner = (
            ingestion_factory(stop) if ingestion_factory else IngestionJobRunner(engine)
        )
        execute(context, job_id, revision, runner.run_once, stop)

    @app.task(name=COLLECTION_TASK, pass_context=True, retry=2)
    def collection(context, *, job_id, revision):
        stop = AbortSignal(context)
        runner = (
            collection_factory(stop)
            if collection_factory
            else CollectionJobRunner(engine, stop_event=stop)
        )
        execute(context, job_id, revision, runner.run_once)

    @app.periodic(cron="* * * * * */2")
    @app.task(
        name="rag.reconcile",
        pass_context=True,
        queue="maintenance",
        retry=2,
    )
    async def reconcile(context, timestamp):
        try:
            await recover(app, engine)
            await asyncio.to_thread(dispatch, engine, schema=schema)
            from .repositories.ingestion import IngestionRepository

            await asyncio.to_thread(IngestionRepository(engine).cleanup)
            await app.job_manager.delete_old_jobs(
                nb_hours=24,
                include_failed=True,
                include_cancelled=True,
                include_aborted=True,
            )
        except Exception:  # noqa: BLE001 - sanitize reconciliation errors
            raise RuntimeError("Background reconciliation unavailable.") from None

    return app


async def run_workers(app):
    # La coda di manutenzione ha un worker separato, anche quando sono in corso indicizzazioni.
    async with app.open_async():
        workers = [
            asyncio.create_task(
                app.run_worker_async(
                    queues=queues,
                    name=name,
                    concurrency=concurrency,
                    install_signal_handlers=False,
                    shutdown_graceful_timeout=5,
                )
            )
            for queues, name, concurrency in [
                (["default"], "execution", 2),
                (["maintenance"], "maintenance", 1),
            ]
        ]
        loop = asyncio.get_running_loop()
        stopping = False

        def cancel_once(worker):
            if not worker.done() and not worker.cancelling():
                worker.cancel()

        def stop(*args):
            nonlocal stopping
            stopping = True
            for worker in workers:
                loop.call_soon_threadsafe(cancel_once, worker)

        previous = signal.signal(signal.SIGTERM, stop)
        unexpected = False
        try:
            await asyncio.wait(workers, return_when=asyncio.FIRST_COMPLETED)
            unexpected = not stopping
        except asyncio.CancelledError:
            pass
        finally:
            stop()
            await asyncio.gather(*workers, return_exceptions=True)
            signal.signal(signal.SIGTERM, previous)
        if unexpected:
            raise RuntimeError(
                "Background worker stopped unexpectedly; restart required."
            )


def main():
    engine = get_engine()
    install(engine)
    dispatch(engine)
    app = build_worker(engine)
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(run_workers(app))


if __name__ == "__main__":
    main()
