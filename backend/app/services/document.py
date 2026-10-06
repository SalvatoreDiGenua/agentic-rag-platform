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
from ..repositories.vector import VectorRepository


class DocumentService:

    def __init__(
        self,
        pdf_extractor_service: PdfExtractorService,
        chunking_service: ChunkingService,
        embedding_service: EmbeddingService,
        vector_repository: VectorRepository,
    ):
        self.pdf_extractor_service = pdf_extractor_service
        self.chunking_service = chunking_service
        self.embedding_service = embedding_service
        self.vector_repository = vector_repository

    def process_document(self, document: Document) -> DocumentUploadResult:
        pages: DocumentPages = self.pdf_extractor_service.extract(document)
        chunks: DocumentChunks = self.chunking_service.chunk(pages)
        embedding: DocumentChunksEmbedding = (
            self.embedding_service.embed_document_chunks(chunks)
        )
        self.vector_repository.insert(embedding)
        return DocumentUploadResult(
            status="processed", document_id=document.id, document_name=document.name
        )
