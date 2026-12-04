# Il download del PDF usa soltanto il repository. Un inizializzatore di embedding che
# fallisce rende visibile qualsiasi accoppiamento accidentale.

from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.documents import router
from app.dependencies.document import get_document_repository
from app.dependencies.scope import get_collection_scope
from app.models.document import Document
from app.services.embedding import get_embedding_service


def test_pdf_download_does_not_initialize_embedding_model():
    document = Document(name="AI Act.pdf", content=b"%PDF-1.7", uploaded_at=None)

    class Repository:
        def get(self, document_id):
            return document if document_id == document.id else None

    def unavailable_embedding():
        raise ValueError("Unsupported embedding model")

    app = FastAPI()
    app.include_router(router, prefix="/documents")
    app.dependency_overrides[get_document_repository] = Repository
    app.dependency_overrides[get_embedding_service] = unavailable_embedding

    app.dependency_overrides[get_collection_scope] = lambda: None
    with TestClient(app) as client:
        response = client.get(f"/documents/{document.id}/file")
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/pdf"
        assert response.content == document.content
        assert client.get(f"/documents/{uuid4()}/file").status_code == 404
