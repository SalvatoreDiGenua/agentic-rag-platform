from uuid import UUID
from ...models.document import (
    Document,
    DocumentChunk,
    DocumentChunks,
    DocumentDetails,
    DocumentMetadata,
    DocumentPage,
    DocumentPages,
    DocumentRetrievedChunks,
)
from abc import ABC, abstractmethod


class DocumentRepository(ABC):
    @abstractmethod
    def get(self, document_id: UUID) -> Document | None: ...

    @abstractmethod
    def insert(
        self,
        document: Document,
        document_pages: DocumentPages,
        document_chunks: DocumentChunks,
    ) -> Document: ...

    @abstractmethod
    def delete(self, document_id: UUID) -> bool: ...

    @abstractmethod
    def list_documents(
        self, limit: int = 20, name_filter: str | None = None
    ) -> list[DocumentMetadata]: ...

    @abstractmethod
    def get_document_details(
        self, document_id: UUID, page_number: int | None = None
    ) -> DocumentDetails | None: ...

    @abstractmethod
    def search(
        self, embedding: list[float], top_k: int, score_threshold: float
    ) -> DocumentRetrievedChunks: ...

    @abstractmethod
    def get_document_page(self, page_id: UUID) -> DocumentPage | None: ...

    @abstractmethod
    def get_document_chunk(self, chunk_id: UUID) -> DocumentChunk | None: ...
