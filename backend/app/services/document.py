# Il servizio coordina la lettura del PDF, la preparazione dei passaggi e la loro
# persistenza.

from uuid import UUID

from fastapi import UploadFile

from ..errors import NoIndexableTextError
from ..models.document import (
    Document,
    DocumentChunks,
    DocumentPages,
    DocumentSummaries,
    DocumentUploadResult,
)
from ..pdf_upload import MAX_DOCUMENT_BYTES, validate_pdf_content, validate_pdf_filename
from ..repositories.document.repository import DocumentRepository
from .chunking import ChunkingService
from .pdf_extractor import PdfExtractorService


class DocumentService:
    def __init__(
        self,
        pdf_extractor_service: PdfExtractorService,
        chunking_service: ChunkingService,
        document_repository: DocumentRepository,
        collection_id: UUID | None = None,
    ):
        self.pdf_extractor_service = pdf_extractor_service
        self.chunking_service = chunking_service
        self.document_repository = document_repository
        self.collection_id = collection_id

    def list(self) -> DocumentSummaries:
        return self.document_repository.list_documents()

    def get(self, document_id: UUID) -> Document | None:
        return self.document_repository.get(document_id)

    def insert(self, document: Document) -> DocumentUploadResult:
        pages: DocumentPages = self.pdf_extractor_service.extract(document)
        chunks: DocumentChunks = self.chunking_service.chunk(pages)
        if not any(chunk.embedding is not None for chunk in chunks):
            raise NoIndexableTextError("This PDF has no searchable text.")
        document_added = self.document_repository.insert(document, pages, chunks)
        if document_added.uploaded_at is None:
            raise RuntimeError("Persisted document is missing its upload timestamp")
        return DocumentUploadResult(
            status="processed",
            document_id=document_added.id,
            document_name=document_added.name,
            uploaded_at=document_added.uploaded_at,
        )

    def delete(self, document_id: UUID) -> bool | None:
        return self.document_repository.delete(document_id)

    async def to_domain_document(self, document: UploadFile | None) -> Document | None:
        if document is None:
            return None

        name = validate_pdf_filename(document.filename)
        # Read at most one byte beyond the limit: never load an unbounded upload.
        content = await document.read(MAX_DOCUMENT_BYTES + 1)
        validate_pdf_content(content)

        return Document(
            name=name,
            content=content,
            uploaded_at=None,
            collection_id=self.collection_id,
        )
