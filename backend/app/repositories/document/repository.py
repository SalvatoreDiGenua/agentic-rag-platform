from uuid import UUID
from ...models.document import (
    Document,
    DocumentChunk,
    DocumentPage,
)
from abc import ABC, abstractmethod


class DocumentRepository(ABC):
    @abstractmethod
    def add(self, document: Document) -> Document: ...

    @abstractmethod
    def delete(self, document_id: UUID) -> bool: ...

    @abstractmethod
    def insert_document_page(self, document_page: DocumentPage) -> DocumentPage: ...

    @abstractmethod
    def insert_document_chunk(self, chunk: DocumentChunk) -> DocumentChunk: ...
