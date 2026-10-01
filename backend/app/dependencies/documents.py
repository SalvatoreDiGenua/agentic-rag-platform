from fastapi import Depends
from ..services.document import DocumentService
from ..services.pdf_extractor import PdfExtractor
from ..services.chunking_service import ChunkingService
from .chunking_service import get_chunking_service


def get_document_service(
    pdf_extractor: PdfExtractor = Depends(PdfExtractor),
    chunking_service: ChunkingService = Depends(get_chunking_service),
) -> DocumentService:
    return DocumentService(pdf_extractor, chunking_service)
