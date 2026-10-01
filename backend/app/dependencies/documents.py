from fastapi import Depends
from ..services.document import DocumentService
from ..services.pdf_extractor import PdfExtractorService
from ..services.chunking import ChunkingService
from ..services.embedding import EmbeddingService
from ..repositories.vector import VectorRepository
from .chunking import get_chunking_service
from .embedding import get_embedding_service
from .vector import get_vector_repository


def get_document_service(
    pdf_extractor_service: PdfExtractorService = Depends(PdfExtractorService),
    chunking_service: ChunkingService = Depends(get_chunking_service),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
    vector_repository: VectorRepository = Depends(get_vector_repository),
) -> DocumentService:
    return DocumentService(
        pdf_extractor_service, chunking_service, embedding_service, vector_repository
    )
