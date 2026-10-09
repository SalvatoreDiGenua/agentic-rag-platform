from uuid import UUID, uuid4
from ..models.document import (
    Document,
    DocumentPages,
    DocumentChunks,
    DocumentUploadResult,
)
from .pdf_extractor import PdfExtractorService
from .chunking import ChunkingService
from ..repositories.document.repository import DocumentRepository


class DocumentService:

    def __init__(
        self,
        pdf_extractor_service: PdfExtractorService,
        chunking_service: ChunkingService,
        document_repository: DocumentRepository,
    ):
        self.pdf_extractor_service = pdf_extractor_service
        self.chunking_service = chunking_service
        self.document_repository = document_repository

    def get(self, document_id: UUID) -> Document | None:
        return self.document_repository.get(document_id)

    def insert(self, document: Document) -> DocumentUploadResult:
        # Generate the parent ID before extraction so every page can reference it.
        if document.id is None:
            document = document.model_copy(update={"id": uuid4()})

        pages: DocumentPages = self.pdf_extractor_service.extract(document)
        chunks: DocumentChunks = self.chunking_service.chunk(pages)
        document_added = self.document_repository.insert(document, pages, chunks)
        return DocumentUploadResult(
            status="processed",
            document_id=document_added.id,  # type: ignore
            document_name=document_added.name,
            uploaded_at=document_added.uploaded_at,  # type: ignore
        )

    def delete(self, document_id: UUID) -> bool | None:
        return self.document_repository.delete(document_id)
