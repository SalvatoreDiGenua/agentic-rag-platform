from ..models.document import Document, DocumentPages, DocumentChunks
from .pdf_extractor import PdfExtractor
from .chunking_service import ChunkingService


class DocumentService:

    def __init__(self, pdf_extractor: PdfExtractor, chunking_service: ChunkingService):
        self.pdf_extractor = pdf_extractor
        self.chunking_service = chunking_service

    def process_document(self, document: Document):
        pages: DocumentPages = self.pdf_extractor.extract(document)
        chunks: DocumentChunks = self.chunking_service.chunk(pages)
        return chunks
