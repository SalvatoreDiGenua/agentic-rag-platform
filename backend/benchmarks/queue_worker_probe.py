# Il processo separato può essere terminato dall'esterno per osservare il recupero del
# job da parte della coda di test.

"""Killable evaluation worker; accepts only the guarded disposable test database."""

import asyncio
import os
import re
import sys
from time import sleep

import procrastinate
import psycopg


def main():
    url = os.environ["TEST_DATABASE_URL"]
    if url not in (
        "postgresql+psycopg://usability_test:usability_local_test@127.0.0.1:55434/usability_ingestion_test",
        "postgresql+psycopg://usability_test:usability_local_test@host.docker.internal:55434/usability_ingestion_test",
    ):
        raise ValueError("Only the disposable queue test database is allowed.")
    schema = sys.argv[1]
    if not re.fullmatch(r"queue_proof_[a-f0-9]{32}", schema):
        raise ValueError("Only a generated queue proof schema is allowed.")
    conninfo = url.replace("postgresql+psycopg://", "postgresql://", 1)
    options = {"options": f"-csearch_path={schema},public"}
    app = procrastinate.App(
        connector=procrastinate.PsycopgConnector(conninfo=conninfo, kwargs=options)
    )

    @app.task(name="probe", pass_context=True)
    def process(context, **kwargs):
        with psycopg.connect(conninfo, **options) as connection:
            connection.execute("INSERT INTO queue_probe_checkpoints(unit) VALUES (1)")
        while True:
            sleep(0.05)

    async def run():
        async with app.open_async():
            await app.run_worker_async(
                install_signal_handlers=False, update_heartbeat_interval=0.02
            )

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(run())


if __name__ == "__main__":
    main()
