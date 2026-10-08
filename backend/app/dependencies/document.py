from fastapi import Depends
from qdrant_client import QdrantClient

from ..config import Settings
from ..dependencies.config import get_settings
from ..repositories.document.qdrant import QdrantVectorRepository
from ..services.document import DocumentService
from ..services.pdf_extractor import PdfExtractorService
from ..services.chunking import ChunkingService
from ..services.embedding import EmbeddingService
from ..repositories.document.repository import DocumentRepository
from .chunking import get_chunking_service
from .embedding import get_embedding_service


def get_document_repository(
    settings: Settings = Depends(get_settings),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> DocumentRepository:
    client = QdrantClient(url=settings.qdrant_url)
    collection_name = settings.qdrant_collection
    return QdrantVectorRepository(
        client=client,
        collection_name=collection_name,
        vector_size=embedding_service.vector_size,
    )


def get_document_service(
    pdf_extractor_service: PdfExtractorService = Depends(PdfExtractorService),
    chunking_service: ChunkingService = Depends(get_chunking_service),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
    document_repository: DocumentRepository = Depends(get_document_repository),
) -> DocumentService:
    return DocumentService(
        pdf_extractor_service, chunking_service, embedding_service, document_repository
    )
