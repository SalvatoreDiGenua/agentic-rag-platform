# L'accettazione HTTP viene isolata dall'elaborazione asincrona per distinguere il
# rifiuto dell'intero lotto dagli errori relativi a un solo file.

from datetime import UTC, datetime
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def api():
    from app.api.ingestion import router
    from app.dependencies.ingestion import get_ingestion_repository

    app = FastAPI()
    app.include_router(router)
    repository = Mock()
    app.dependency_overrides[get_ingestion_repository] = lambda: repository
    with TestClient(app) as client:
        yield client, repository


def dto():
    from app.models.ingestion import IngestionJob

    return IngestionJob(
        id=uuid4(),
        filename="valid.pdf",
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


def test_acceptance_ordered_mixed_files_without_processing(api):
    client, repository = api
    job = dto()
    repository.enqueue.return_value = job
    with patch(
        "app.services.pdf_extractor.PdfExtractorService.extract",
        side_effect=AssertionError("must enqueue only"),
    ):
        response = client.post(
            "/ingestion/jobs",
            data={"idempotency_keys": [str(uuid4()), str(uuid4())]},
            files=[
                ("files", ("bad.pdf", b"bad", "application/pdf")),
                ("files", ("valid.pdf", b"%PDF-fixture", "application/pdf")),
            ],
        )
    assert response.status_code == 202
    items = response.json()["items"]
    assert [item["filename"] for item in items] == ["bad.pdf", "valid.pdf"]
    assert items[0]["error_code"] == "invalid_pdf" and items[0]["job"] is None
    assert items[1]["job"]["id"] == str(job.id)
    assert repository.enqueue.call_count == 1


def test_key_shape_rejected_before_admission(api):
    client, repository = api
    key = str(uuid4())
    response = client.post(
        "/ingestion/jobs",
        data={"idempotency_keys": [key, key]},
        files=[("files", ("x.pdf", b"%PDF-")), ("files", ("y.pdf", b"%PDF-"))],
    )
    assert response.status_code == 422
    repository.enqueue.assert_not_called()
    response = client.post(
        "/ingestion/jobs",
        data={"idempotency_keys": [key, str(uuid4())]},
        files=[("files", ("x.pdf", b"%PDF-"))],
    )
    assert response.status_code == 422
    repository.enqueue.assert_not_called()


def test_batch_bytes_rejected_before_any_file_is_accepted(api):
    client, repository = api
    with patch("app.pdf_upload.MAX_BATCH_BYTES", 10):
        response = client.post(
            "/ingestion/jobs",
            data={"idempotency_keys": [str(uuid4()), str(uuid4())]},
            files=[("files", ("x.pdf", b"%PDF-a")), ("files", ("y.pdf", b"%PDF-b"))],
        )
    assert response.status_code == 413
    repository.enqueue.assert_not_called()


def test_oversized_file_is_a_per_file_error_even_with_an_invalid_name(api):
    client, repository = api
    repository.enqueue.return_value = dto()
    with patch("app.pdf_upload.MAX_DOCUMENT_BYTES", 8):
        response = client.post(
            "/ingestion/jobs",
            data={"idempotency_keys": [str(uuid4()), str(uuid4())]},
            files=[
                ("files", ("oversized.txt", b"non-PDF bytes")),
                ("files", ("valid.PDF", b"%PDF-1.7")),
            ],
        )

    assert response.status_code == 202
    oversized, valid = response.json()["items"]
    assert oversized["error_code"] == "file_too_large"
    assert oversized["error"] == "PDF exceeds the 20 MiB upload limit."
    assert valid["job"] is not None
    assert repository.enqueue.call_count == 1


def test_idempotency_conflict_is_per_file_and_quota_is_429(api):
    from app.repositories.ingestion import IngestionCapacity, IngestionConflict

    client, repository = api
    repository.enqueue.side_effect = [IngestionConflict("Upload key conflicts."), dto()]
    response = client.post(
        "/ingestion/jobs",
        data={"idempotency_keys": [str(uuid4()), str(uuid4())]},
        files=[("files", ("x.pdf", b"%PDF-")), ("files", ("y.pdf", b"%PDF-"))],
    )
    assert response.status_code == 202
    assert response.json()["items"][0]["error_code"] == "idempotency_conflict"
    repository.retry.side_effect = IngestionCapacity("Please retry later.")
    assert client.post(f"/ingestion/jobs/{uuid4()}/retry").status_code == 429


def test_status_scope_and_missing_jobs(api):
    client, repository = api
    repository.list.return_value = []
    assert client.get("/ingestion/jobs").json() == []
    repository.list.assert_called_with(None)
    identifier, scope = uuid4(), uuid4()
    repository.get.side_effect = LookupError("Job not found.")
    assert (
        client.get(f"/ingestion/jobs/{identifier}?collection_id={scope}").status_code
        == 404
    )
    repository.get.assert_called_with(identifier, collection_id=scope)
