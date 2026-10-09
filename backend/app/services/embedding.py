from fastembed import TextEmbedding
from collections.abc import Iterable


class EmbeddingService:

    def __init__(self, embedding_model: TextEmbedding):
        self.embedding_model = embedding_model

    @property
    def vector_size(self) -> int:
        return self.embedding_model.embedding_size

    def embed(self, text: str) -> list[float]:
        return self.__get_embed_from_model(self.embedding_model.embed([text]))

    def __get_embed_from_model(self, model: Iterable[Iterable[float]]) -> list[float]:
        return [float(value) for value in list(model)[0]]
