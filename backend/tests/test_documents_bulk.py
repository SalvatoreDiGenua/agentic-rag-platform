# L'esito resta associato al file nell'ordine originale del lotto, anche quando un
# elemento fallisce o la risposta viene inviata in streaming.

import json
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.documents import router
from app.dependencies.document import get_document_service
from app.models.document import DocumentUploadResult
from app.services.document import DocumentService


@pytest.fixture
def client():
    class TestDocumentService:
        to_domain_document = DocumentService.to_domain_document
        collection_id = None

        def insert(self, document):
            if document.name == "failed.pdf":
                raise RuntimeError("Internal error")
            return DocumentUploadResult(
                status="processed",
                document_id=document.id,
                document_name=document.name,
                uploaded_at=datetime.now(UTC),
            )

    app = FastAPI()
    app.include_router(router, prefix="/documents")
    app.dependency_overrides[get_document_service] = TestDocumentService
    with TestClient(app) as test_client:
        yield test_client


def test_bulk_returns_ordered_results_and_continues_after_failure(client):
    response = client.post(
        "/documents/bulk",
        files=[
            ("files", ("invalid.pdf", b"not a PDF")),
            ("files", ("failed.pdf", b"%PDF-1.7")),
            ("files", ("valid.pdf", b"%PDF-1.7")),
        ],
    )

    assert response.status_code == 200
    invalid, failed, valid = response.json()
    assert invalid["filename"] == "invalid.pdf"
    assert invalid["error"] == "Invalid PDF file signature."
    assert failed["filename"] == "failed.pdf"
    assert failed["error"] == "Could not process PDF."
    assert valid["document"]["document_name"] == "valid.pdf"
    assert valid["error"] is None


def test_bulk_streams_one_result_per_file_when_requested(client):
    response = client.post(
        "/documents/bulk",
        files=[
            ("files", ("first.pdf", b"%PDF-1.7")),
            ("files", ("second.pdf", b"invalid")),
        ],
        headers={"Accept": "application/x-ndjson"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/x-ndjson"
    first, second = map(json.loads, response.text.splitlines())
    assert first["document"]["document_name"] == "first.pdf"
    assert second["filename"] == "second.pdf"
    assert second["error"] == "Invalid PDF file signature."


def test_bulk_rejects_more_than_ten_files(client):
    response = client.post(
        "/documents/bulk", files=[("files", ("file.pdf", b"%PDF-1.7"))] * 11
    )

    assert response.status_code == 422


def test_bulk_rejects_oversized_combined_files(client, monkeypatch):
    monkeypatch.setattr("app.pdf_upload.MAX_BATCH_BYTES", 10)

    response = client.post(
        "/documents/bulk", files=[("files", ("file.pdf", b"%PDF-1.7"))] * 2
    )

    assert response.status_code == 413


def test_bulk_rejects_oversized_stream_without_content_length(client, monkeypatch):
    monkeypatch.setattr("app.pdf_upload.MAX_BODY_BYTES", 32)

    response = client.post(
        "/documents/bulk",
        content=iter(
            [b"--test\r\n", b'Content-Disposition: form-data; name="files"\r\n']
        ),
        headers={"Content-Type": "multipart/form-data; boundary=test"},
    )

    assert response.status_code == 413
