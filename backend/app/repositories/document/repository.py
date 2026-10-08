from uuid import UUID
from ...models.document import (
    Document,
    DocumentChunk,
    DocumentChunks,
    DocumentPage,
    DocumentPages,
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
    def get_document_page(self, page_id: UUID) -> DocumentPage | None: ...

    @abstractmethod
    def __insert_document_page(self, document_page: DocumentPage) -> DocumentPage: ...

    @abstractmethod
    def get_document_chunk(self, chunk_id: UUID) -> DocumentChunk | None: ...

    @abstractmethod
    def __insert_document_chunk(
        self, document_chunk: DocumentChunk
    ) -> DocumentChunk: ...
