from ...models.document import (
    DocumentChunksEmbedding,
    DocumentRetrievedChunks,
    DocumentVectors,
)
from abc import ABC, abstractmethod


class DocumentRepository(ABC):
    @abstractmethod
    def insert(self, embeddings: DocumentChunksEmbedding) -> None: ...

    @abstractmethod
    def search(
        self, embedding: list[float], top_k: int, score_threshold: float
    ) -> DocumentRetrievedChunks: ...

    @abstractmethod
    def get_all_vector(self) -> DocumentVectors: ...
