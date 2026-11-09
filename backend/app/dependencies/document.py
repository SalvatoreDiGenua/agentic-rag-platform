from fastapi import BackgroundTasks, Depends
from ..config import Settings
from ..knowledge_graph.indexing import index_in_background
from ..repositories.document.postgres import PostgresDocumentRepository
from ..services.document import DocumentService
from ..services.pdf_extractor import PdfExtractorService
from ..services.chunking import ChunkingService
from ..repositories.document.repository import DocumentRepository
from .chunking import get_chunking_service
from .database import get_session
from .config import get_settings
from sqlalchemy.orm import Session


def get_document_repository(
    session: Session = Depends(get_session),
) -> DocumentRepository:
    return PostgresDocumentRepository(
        session=session,
    )


def get_document_service(
    background_tasks: BackgroundTasks,
    pdf_extractor_service: PdfExtractorService = Depends(PdfExtractorService),
    chunking_service: ChunkingService = Depends(get_chunking_service),
    document_repository: DocumentRepository = Depends(get_document_repository),
    settings: Settings = Depends(get_settings),
) -> DocumentService:
    def schedule(document_id):
        background_tasks.add_task(index_in_background, document_id)

    return DocumentService(
        pdf_extractor_service,
        chunking_service,
        document_repository,
        schedule_graph_index=schedule if settings.graph_auto_index else None,
    )
