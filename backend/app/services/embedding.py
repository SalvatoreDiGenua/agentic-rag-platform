from fastembed import TextEmbedding
from collections.abc import Iterable


class EmbeddingService:

    def __init__(self, embedding_model: TextEmbedding):
        self.embedding_model = embedding_model

    @property
    def vector_size(self) -> int:
        return self.embedding_model.embedding_size

    def embed(self, text: str) -> list[float]:
        return self.embed_many([text])[0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        """Embedding di più testi in una sola chiamata (batch): molto più
        veloce che chiamare `embed` in un ciclo."""
        if not texts:
            return []
        return self.__to_float_lists(self.embedding_model.embed(texts))

    def __to_float_lists(
        self, vectors: Iterable[Iterable[float]]
    ) -> list[list[float]]:
        return [[float(value) for value in vector] for vector in vectors]
