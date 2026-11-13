"""Queue adoption proofs; never connect to an application database."""

import asyncio
import os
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


def defer(session, identifier, *, task="probe", lock=None):
    producer = procrastinate.App(connector=procrastinate.SyncPsycopgConnector())
    session.execute(
        text("INSERT INTO domain_probe(id) VALUES (:id)"), {"id": identifier}
    )
    return producer.configure_task(
        task, connection=session.connection().connection.driver_connection, lock=lock
    ).defer(job_id=str(identifier), revision=str(uuid4()))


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
    app = procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo=engine.url.set(drivername="postgresql").render_as_string(
                hide_password=False
            ),
            kwargs={"options": f"-csearch_path={schema},public"},
        )
    )

    @app.task(name="probe")
    def process(*, job_id, revision):
        received.append(job_id)

    async def drain():
        async with app.open_async():
            await app.run_worker_async(wait=False, install_signal_handlers=False)
            await app.run_worker_async(wait=False, install_signal_handlers=False)

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(drain())
    assert received == [str(identifier)]
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT status::text FROM procrastinate_jobs"))
            == "succeeded"
        )
