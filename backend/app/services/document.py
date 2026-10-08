from ..models.document import (
    Document,
    DocumentPages,
    DocumentChunks,
    DocumentChunksEmbedding,
    DocumentUploadResult,
)
from .pdf_extractor import PdfExtractorService
from .chunking import ChunkingService
from .embedding import EmbeddingService
from ..repositories.document.repository import DocumentRepository


class DocumentService:

    def __init__(
        self,
        pdf_extractor_service: PdfExtractorService,
        chunking_service: ChunkingService,
        embedding_service: EmbeddingService,
        document_repository: DocumentRepository,
    ):
        self.pdf_extractor_service = pdf_extractor_service
        self.chunking_service = chunking_service
        self.embedding_service = embedding_service
        self.document_repository = document_repository

    def process_document(self, document: Document) -> DocumentUploadResult:
        pages: DocumentPages = self.pdf_extractor_service.extract(document)
        chunks: DocumentChunks = self.chunking_service.chunk(pages)
        embedding: DocumentChunksEmbedding = (
            self.embedding_service.embed_document_chunks(chunks)
        )
        self.document_repository.insert(document, pages, chunks)
        return DocumentUploadResult(
            status="processed", document_id=None, document_name=document.name
        )
