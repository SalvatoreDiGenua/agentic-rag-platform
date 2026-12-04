# I test esercitano transazioni e worker reali di Procrastinate per misurare gli effetti
# di arresti, concorrenza e annullamenti sulla coda.

"""Queue adoption proofs; never connect to an application database."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

procrastinate = pytest.importorskip("procrastinate")
URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="isolated TEST_DATABASE_URL not set")


@pytest.fixture
def queue_database():
    assert URL in (
        "postgresql+psycopg://usability_test:usability_local_test@127.0.0.1:55434/usability_ingestion_test",
        "postgresql+psycopg://usability_test:usability_local_test@host.docker.internal:55434/usability_ingestion_test",
    )
    engine = create_engine(URL)
    schema = "queue_proof_" + uuid4().hex
    with engine.begin() as connection:
        assert (
            connection.scalar(text("SELECT current_database()"))
            == "usability_ingestion_test"
        )
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    scoped = create_engine(
        URL, connect_args={"options": f"-csearch_path={schema},public"}
    )
    try:
        with scoped.begin() as connection:
            connection.connection.driver_connection.execute(
                procrastinate.schema.SchemaManager.get_schema(), prepare=False
            )
            connection.execute(text("CREATE TABLE domain_probe (id uuid PRIMARY KEY)"))
        yield scoped, schema
    finally:
        scoped.dispose()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def defer(session, identifier, *, task="probe", lock=None, queue=None):
    producer = procrastinate.App(connector=procrastinate.SyncPsycopgConnector())
    session.execute(
        text("INSERT INTO domain_probe(id) VALUES (:id)"), {"id": identifier}
    )
    return producer.configure_task(
        task,
        connection=session.connection().connection.driver_connection,
        lock=lock,
        queue=queue,
    ).defer(job_id=str(identifier), revision=str(uuid4()))


def worker_app(engine, schema):
    return procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo=engine.url.set(drivername="postgresql").render_as_string(
                hide_password=False
            ),
            kwargs={"options": f"-csearch_path={schema},public"},
        )
    )


def run_async(coroutine):
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        return runner.run(coroutine)


def test_sqlalchemy_psycopg_enqueue_commits_and_rolls_back_with_domain_rows(
    queue_database,
):
    engine, _ = queue_database
    committed, rolled_back = uuid4(), uuid4()
    with Session(engine) as session, session.begin():
        queue_id = defer(session, committed)
    with (
        pytest.raises(RuntimeError, match="publication failed"),
        Session(engine) as session,
        session.begin(),
    ):
        defer(session, rolled_back)
        raise RuntimeError("publication failed")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM domain_probe")) == 1
        assert connection.scalar(text("SELECT id FROM domain_probe")) == committed
        assert connection.scalar(text("SELECT count(*) FROM procrastinate_jobs")) == 1
        assert connection.scalar(text("SELECT id FROM procrastinate_jobs")) == queue_id
        args = connection.scalar(text("SELECT args FROM procrastinate_jobs"))
        assert set(args) == {"job_id", "revision"}
        assert args["job_id"] == str(committed)


def test_real_worker_executes_the_committed_identifier_once(queue_database):
    engine, schema = queue_database
    identifier = uuid4()
    with Session(engine) as session, session.begin():
        defer(session, identifier)
    received = []
    app = worker_app(engine, schema)

    @app.task(name="probe")
    def process(*, job_id, revision):
        received.append(job_id)

    async def drain():
        async with app.open_async():
            await app.run_worker_async(wait=False, install_signal_handlers=False)
            await app.run_worker_async(wait=False, install_signal_handlers=False)

    run_async(drain())
    assert received == [str(identifier)]
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT status::text FROM procrastinate_jobs"))
            == "succeeded"
        )


def test_three_attempt_budget_is_not_three_additional_retries(queue_database):
    from procrastinate.retry import RetryStrategy

    engine, schema = queue_database
    with Session(engine) as session, session.begin():
        defer(session, uuid4())
    app = worker_app(engine, schema)
    attempts = []

    @app.task(name="probe", pass_context=True, retry=RetryStrategy(max_attempts=2))
    def unavailable(context, **kwargs):
        attempts.append(context.job.attempts)
        raise TimeoutError("safe simulated provider outage")

    async def drain():
        async with app.open_async():
            await app.run_worker_async(wait=False, install_signal_handlers=False)

    run_async(drain())
    assert attempts == [0, 1, 2]
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT status::text FROM procrastinate_jobs"))
            == "failed"
        )


def test_queue_cancellation_rolls_back_with_domain_transaction(queue_database):
    engine, schema = queue_database
    producer = procrastinate.App(connector=procrastinate.SyncPsycopgConnector())
    with Session(engine) as session, session.begin():
        queue_id = defer(session, uuid4())
    with pytest.raises(RuntimeError), Session(engine) as session, session.begin():
        assert producer.job_manager.cancel_job_by_id(
            queue_id, connection=session.connection().connection.driver_connection
        )
        raise RuntimeError("domain cancellation rolled back")
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT status::text FROM procrastinate_jobs"))
            == "todo"
        )
    with Session(engine) as session, session.begin():
        assert producer.job_manager.cancel_job_by_id(
            queue_id, connection=session.connection().connection.driver_connection
        )
    app = worker_app(engine, schema)
    executed = []

    @app.task(name="probe")
    def process(**kwargs):
        executed.append(True)

    async def drain():
        async with app.open_async():
            await app.run_worker_async(wait=False, install_signal_handlers=False)

    run_async(drain())
    assert executed == []


def test_sync_worker_observes_abort_before_next_batch_and_publication(queue_database):
    from procrastinate.exceptions import JobAborted

    engine, schema = queue_database
    with Session(engine) as session, session.begin():
        queue_id = defer(session, uuid4())
    app = worker_app(engine, schema)
    started, finished, abort_observed = Event(), Event(), Event()
    processed_batches, published = [], []

    @app.task(name="probe", pass_context=True)
    def process(context, **kwargs):
        processed_batches.append(1)
        started.set()
        try:
            # A synchronous parser/model call must poll should_abort itself.
            for _ in range(500):
                if context.should_abort():
                    abort_observed.set()
                    raise JobAborted()
                finished.wait(0.01)
            processed_batches.append(2)
            published.append(True)
        finally:
            finished.set()

    async def abort_running():
        async with app.open_async():
            worker = asyncio.create_task(
                app.run_worker_async(
                    wait=False,
                    install_signal_handlers=False,
                    abort_job_polling_interval=0.01,
                )
            )
            try:
                assert await asyncio.to_thread(started.wait, 5)
                assert await app.job_manager.cancel_job_by_id_async(
                    queue_id, abort=True
                )
                await asyncio.wait_for(worker, 7)
            finally:
                if not worker.done():
                    worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)

    run_async(abort_running())
    assert abort_observed.is_set()
    assert processed_batches == [1]
    assert published == []
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT status::text FROM procrastinate_jobs"))
            == "aborted"
        )


@pytest.mark.parametrize("slots", [1, 2, 4])
def test_two_independent_workers_share_execution_locks(queue_database, slots):
    engine, schema = queue_database
    with Session(engine) as session, session.begin():
        for index in range(8):
            defer(
                session,
                uuid4(),
                lock=f"ingestion-slot:{index % slots}",
                queue=f"worker{index % 2}",
            )
    applications = [worker_app(engine, schema), worker_app(engine, schema)]
    active, peak, completed = 0, 0, []
    worker_names = set()
    all_done = asyncio.Event()

    async def process(context, **kwargs):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        worker_names.add(context.worker_name)
        try:
            await asyncio.sleep(0.05)
            completed.append(True)
            if len(completed) == 8:
                all_done.set()
        finally:
            active -= 1

    for app in applications:
        app.task(name="probe", pass_context=True)(process)

    async def drain():
        async with applications[0].open_async(), applications[1].open_async():
            workers = [
                asyncio.create_task(
                    app.run_worker_async(
                        wait=True,
                        name=f"worker{index}",
                        queues=[f"worker{index}"],
                        concurrency=4,
                        fetch_job_polling_interval=0.02,
                        install_signal_handlers=False,
                    )
                )
                for index, app in enumerate(applications)
            ]
            try:
                await asyncio.wait_for(all_done.wait(), 5)
            finally:
                for worker in workers:
                    worker.cancel()
                await asyncio.gather(*workers, return_exceptions=True)

    run_async(drain())
    assert 1 <= peak <= slots
    assert len(completed) == 8
    assert worker_names == {"worker0", "worker1"}
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM procrastinate_jobs WHERE status = 'succeeded'"
                )
            )
            == 8
        )


def test_stalled_worker_recovery_uses_heartbeat_not_long_task_duration(queue_database):
    engine, schema = queue_database
    with Session(engine) as session, session.begin():
        queue_id = defer(session, uuid4())
    app = worker_app(engine, schema)

    async def simulate_worker_loss():
        async with app.open_async():
            worker_id = await app.job_manager.register_worker()
            job = await app.job_manager.fetch_job(queues=None, worker_id=worker_id)
            assert job.id == queue_id
            assert (
                list(
                    await app.job_manager.get_stalled_jobs(seconds_since_heartbeat=120)
                )
                == []
            )
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE procrastinate_workers SET last_heartbeat = now() - interval '121 seconds' WHERE id = :id"
                    ),
                    {"id": worker_id},
                )
            stalled = list(
                await app.job_manager.get_stalled_jobs(seconds_since_heartbeat=120)
            )
            assert [item.id for item in stalled] == [queue_id]
            await app.job_manager.retry_job(stalled[0])
            await app.job_manager.unregister_worker(worker_id)

    run_async(simulate_worker_loss())
    received = []

    @app.task(name="probe")
    def process(**kwargs):
        received.append(True)

    async def drain():
        async with app.open_async():
            await app.run_worker_async(wait=False, install_signal_handlers=False)

    run_async(drain())
    assert received == [True]


def test_killed_worker_recovers_without_losing_committed_progress(queue_database):
    engine, schema = queue_database
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE queue_probe_checkpoints(unit integer PRIMARY KEY)")
        )
    with Session(engine) as session, session.begin():
        queue_id = defer(session, uuid4())
    script = Path(__file__).parents[2] / "benchmarks" / "queue_worker_probe.py"
    child = subprocess.Popen(
        [sys.executable, "-B", str(script), schema],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    try:
        deadline = monotonic() + 12
        while True:
            assert child.poll() is None, "evaluation worker exited before checkpoint"
            with engine.connect() as connection:
                started = connection.scalar(
                    text("SELECT count(*) FROM queue_probe_checkpoints")
                )
            if started:
                break
            assert monotonic() < deadline, "evaluation worker did not checkpoint"
            sleep(0.02)
        child.kill()
        child.wait(timeout=5)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
        child.stderr.close()

    app = worker_app(engine, schema)
    completed = []

    @app.task(name="probe")
    def resume(**kwargs):
        with engine.begin() as connection:
            assert list(
                connection.scalars(text("SELECT unit FROM queue_probe_checkpoints"))
            ) == [1]
            connection.execute(
                text("INSERT INTO queue_probe_checkpoints(unit) VALUES (2)")
            )
        completed.append(True)

    async def recover():
        async with app.open_async():
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE procrastinate_workers SET last_heartbeat = now() - interval '121 seconds'"
                    )
                )
            stalled = list(
                await app.job_manager.get_stalled_jobs(seconds_since_heartbeat=120)
            )
            assert [job.id for job in stalled] == [queue_id]
            await app.job_manager.retry_job(stalled[0])
            await app.run_worker_async(wait=False, install_signal_handlers=False)

    run_async(recover())
    assert completed == [True]
    with engine.connect() as connection:
        assert list(
            connection.scalars(
                text("SELECT unit FROM queue_probe_checkpoints ORDER BY unit")
            )
        ) == [1, 2]
        assert (
            connection.scalar(text("SELECT status::text FROM procrastinate_jobs"))
            == "succeeded"
        )
