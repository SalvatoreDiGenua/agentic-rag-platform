from fastapi import Depends
from ..repositories.document.postgres import PostgresDocumentRepository
from ..services.document import DocumentService
from ..services.pdf_extractor import PdfExtractorService
from ..services.chunking import ChunkingService
from ..repositories.document.repository import DocumentRepository
from .chunking import get_chunking_service
from .database import get_session
from sqlalchemy.orm import Session


def get_document_repository(
    session: Session = Depends(get_session),
) -> DocumentRepository:
    return PostgresDocumentRepository(
        session=session,
    )


def get_document_service(
    pdf_extractor_service: PdfExtractorService = Depends(PdfExtractorService),
    chunking_service: ChunkingService = Depends(get_chunking_service),
    document_repository: DocumentRepository = Depends(get_document_repository),
) -> DocumentService:
    return DocumentService(pdf_extractor_service, chunking_service, document_repository)
