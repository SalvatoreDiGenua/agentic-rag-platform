# Il worker viene provato con uno stop anticipato e con un heartbeat rifiutato. Il DTO
# pubblico omette il PDF e le informazioni interne del lease.

from datetime import UTC, datetime
from uuid import uuid4


def test_job_dto_does_not_export_retained_payload_or_leases():
    from app.models.ingestion import IngestionJob

    job = IngestionJob(
        id=uuid4(),
        filename="x.pdf",
        collection_id=None,
        document_id=None,
        status="pending",
        stage="queued",
        completed_units=0,
        total_units=None,
        attempts=0,
        revision=uuid4(),
        error_code=None,
        error=None,
        retryable=False,
        cancellable=True,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    assert (
        not {"source", "lease_token", "lease_until", "content_sha256"}
        & job.model_dump().keys()
    )


def test_stopped_runner_does_not_claim_or_construct_processor():
    from threading import Event
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.services.ingestion import IngestionJobRunner

    factory = Mock()
    runner = IngestionJobRunner(
        Mock(), settings=SimpleNamespace(), processor_factory=factory
    )
    runner.repository = Mock()
    stop = Event()
    stop.set()
    assert runner.run_once(stop) is False
    runner.repository.claim.assert_not_called()
    factory.assert_not_called()


def test_heartbeat_rejection_signals_cooperative_stop():
    from threading import Event
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.services.ingestion import IngestionJobRunner

    runner = IngestionJobRunner(Mock(), settings=SimpleNamespace())
    runner.repository = Mock()
    runner.repository.heartbeat.return_value = False
    finished, lost, stop = Mock(), Event(), Event()
    finished.wait.return_value = False
    runner._heartbeat(Mock(), finished, lost, stop)
    assert lost.is_set()


def test_progress_rejection_stops_without_a_separate_lease_read():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.services.ingestion import IngestionJobRunner

    processor = Mock()
    runner = IngestionJobRunner(
        Mock(), settings=SimpleNamespace(), processor_factory=lambda: processor
    )
    repo = runner.repository = Mock()
    repo.progress.return_value = False
    processor.prepare.side_effect = lambda claim, progress, check: progress(
        "chunking", 1, 2
    )
    assert runner.run_once()
    repo.progress.assert_called_once_with(repo.claim.return_value, "chunking", 1, 2)
    repo.current.assert_called_once_with(repo.claim.return_value)
    repo.publish.assert_not_called()
    repo.fail.assert_not_called()
