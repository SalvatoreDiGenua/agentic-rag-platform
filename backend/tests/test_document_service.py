# Un documento senza vettori validi deve fallire prima del salvataggio, così non rimane
# un PDF che la ricerca non potrebbe restituire.

from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.documents import router
from app.dependencies.document import (
    get_document_service,
    get_scoped_document_repository,
)
from app.errors import InvalidDocumentError
from app.models.document import Document
from app.services.document import DocumentService


def test_zero_vector_document_never_persists():
    extractor, chunker, repository = Mock(), Mock(), Mock()
    chunker.chunk.return_value = []
    service = DocumentService(extractor, chunker, repository)
    with pytest.raises(InvalidDocumentError, match="searchable"):
        service.insert(Document(name="x.pdf", content=b"%PDF-", uploaded_at=None))
    repository.insert.assert_not_called()


def test_delete_uses_scoped_repository_without_initializing_upload():
    app = FastAPI()
    app.include_router(router, prefix="/documents")
    repository = Mock()
    repository.delete.return_value = True
    app.dependency_overrides[get_scoped_document_repository] = lambda: repository
    app.dependency_overrides[get_document_service] = lambda: pytest.fail(
        "Deletion must not initialize the upload service."
    )
    document_id = uuid4()
    with TestClient(app) as client:
        response = client.delete(f"/documents/{document_id}")
    assert response.status_code == 200 and response.json() is True
    repository.delete.assert_called_once_with(document_id)
