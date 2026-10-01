from ..models.document import DocumentChunksEmbedding
from abc import ABC, abstractmethod


class VectorRepository(ABC):
    @abstractmethod
    def insert(self, embeddings: DocumentChunksEmbedding) -> None:
        pass
