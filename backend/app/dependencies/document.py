from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..repositories.document.postgres import PostgresDocumentRepository
from ..repositories.document.repository import DocumentRepository
from ..services.chunking import ChunkingService
from ..services.document import DocumentService
from ..services.pdf_extractor import PdfExtractorService
from .chunking import get_chunking_service
from .database import get_session
from .scope import get_collection_scope


def get_document_repository(
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DocumentRepository:
    return PostgresDocumentRepository(
        session=session,
        auto_graph_index=settings.graph_auto_index,
        embedding_model=settings.embedding_model,
    )


def get_scoped_document_repository(
    request: Request,
    document_repository: DocumentRepository = Depends(get_document_repository),
    collection_id: UUID | None = Depends(get_collection_scope),
) -> DocumentRepository:
    # Queste rotte leggono in un ambito esplicito. Con ambito attivo, None indica i
    # documenti senza collezione.
    if isinstance(document_repository, PostgresDocumentRepository) and (
        "collection_id" in request.query_params
        or "conversation_id" in request.path_params
        or "collection_id" in request.path_params
        or (request.method == "GET" and request.url.path.rstrip("/") == "/documents")
    ):
        return PostgresDocumentRepository(
            document_repository.session,
            collection_id=collection_id,
            scoped=True,
            auto_graph_index=document_repository.auto_graph_index,
            embedding_model=document_repository.embedding_model,
        )
    return document_repository


def get_document_service(
    pdf_extractor_service: PdfExtractorService = Depends(PdfExtractorService),
    chunking_service: ChunkingService = Depends(get_chunking_service),
    document_repository: DocumentRepository = Depends(get_scoped_document_repository),
    collection_id: UUID | None = Depends(get_collection_scope),
) -> DocumentService:
    return DocumentService(
        pdf_extractor_service,
        chunking_service,
        document_repository,
        collection_id=collection_id,
    )
