# Eventi di sistema e terminazioni inattese sono simulati per osservare l'arresto
# coordinato dei due worker e l'eventuale richiesta di riavvio.

import asyncio
import signal
from contextlib import asynccontextmanager

import pytest

from app.jobs import run_workers


class Workers:
    def __init__(self, *, terminate=False):
        self.terminate = terminate
        self.started = set()
        self.cleaned = set()

    @asynccontextmanager
    async def open_async(self):
        yield self

    async def run_worker_async(self, *, name, **kwargs):
        self.started.add(name)
        if not self.terminate and name == "execution":
            return
        try:
            if self.terminate:
                while len(self.started) < 2:
                    await asyncio.sleep(0)
                signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0.02)
            self.cleaned.add(name)


def test_unexpected_worker_exit_stops_sibling_and_requests_restart():
    app = Workers()
    with (
        asyncio.Runner() as runner,
        pytest.raises(RuntimeError, match="worker stopped"),
    ):
        runner.run(asyncio.wait_for(run_workers(app), 1))
    assert app.cleaned == {"maintenance"}


def test_sigterm_cleans_both_workers_without_double_cancellation():
    app = Workers(terminate=True)
    with asyncio.Runner() as runner:
        runner.run(asyncio.wait_for(run_workers(app), 1))
    assert app.cleaned == {"execution", "maintenance"}
