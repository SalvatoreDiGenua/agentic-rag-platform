from ..models.document import DocumentChunksEmbedding, DocumentRetrievedChunks
from abc import ABC, abstractmethod


class VectorRepository(ABC):
    @abstractmethod
    def insert(self, embeddings: DocumentChunksEmbedding) -> None: ...

    @abstractmethod
    def search(self, embedding: list[float], top_k: int) -> DocumentRetrievedChunks: ...
