from typing import Any
from uuid import UUID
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
        pages: DocumentPages = self.pdf_extractor_service.extract(document)
        chunks: DocumentChunks = self.chunking_service.chunk(pages)
        document_added = self.document_repository.insert(document, pages, chunks)
        return DocumentUploadResult(
            status="processed",
            document_id=document_added.id,
            document_name=document_added.name,
            uploaded_at=document_added.uploaded_at,  # type: ignore
        )

    def delete(self, document_id: UUID) -> bool | None:
        return self.document_repository.delete(document_id)

    async def to_domain_document(self, document: Any) -> Document | None:
        if document is None:
            return None

        name = document.filename
        if name is None:
            return None

        content = await document.read()
        return Document(name=name, content=content, uploaded_at=None)
