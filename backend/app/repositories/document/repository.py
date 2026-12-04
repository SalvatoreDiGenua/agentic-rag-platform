from abc import ABC, abstractmethod
from uuid import UUID

from ...models.document import (
    Document,
    DocumentChunk,
    DocumentChunks,
    DocumentPage,
    DocumentPageDetails,
    DocumentPages,
    DocumentRetrievedChunk,
    DocumentRetrievedChunks,
    DocumentSummaries,
    DocumentVector,
)


# Il contratto consente ai servizi di usare documenti, pagine e risultati di ricerca
# senza dipendere da SQLAlchemy.
class DocumentRepository(ABC):
    @abstractmethod
    def get(self, document_id: UUID) -> Document | None: ...

    @abstractmethod
    def get_all_vector(self) -> list[DocumentVector]: ...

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
    def search(
        self, embedding: list[float], top_k: int, score_threshold: float
    ) -> DocumentRetrievedChunks: ...

    @abstractmethod
    def search_lexical(self, query: str, top_k: int) -> DocumentRetrievedChunks: ...

    @abstractmethod
    def get_parent_chunks(
        self, parent_ids: list[UUID]
    ) -> dict[UUID, DocumentRetrievedChunk]: ...

    @abstractmethod
    def get_document_page(self, page_id: UUID) -> DocumentPage | None: ...

    @abstractmethod
    def get_document_chunk(self, chunk_id: UUID) -> DocumentChunk | None: ...

    @abstractmethod
    def list_documents(self) -> DocumentSummaries: ...

    @abstractmethod
    def get_page_details(self, page_id: UUID) -> DocumentPageDetails | None: ...
