from fastapi import Depends
from ..services.document import DocumentService
from ..services.pdf_extractor import PdfExtractorService
from ..services.chunking import ChunkingService
from ..services.embedding import EmbeddingService
from .chunking import get_chunking_service
from .embedding import get_embedding_service


def get_document_service(
    pdf_extractor_service: PdfExtractorService = Depends(PdfExtractorService),
    chunking_service: ChunkingService = Depends(get_chunking_service),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> DocumentService:
    return DocumentService(pdf_extractor_service, chunking_service, embedding_service)
