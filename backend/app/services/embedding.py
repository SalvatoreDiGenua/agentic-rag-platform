from fastembed import TextEmbedding
from ..models.document import (
    DocumentChunks,
    DocumentChunkEmbedding,
    DocumentChunksEmbedding,
)
from collections.abc import Iterable


class EmbeddingService:

    def __init__(self, embedding_model: TextEmbedding):
        self.embedding_model = embedding_model

    @property
    def vector_size(self) -> int:
        return self.embedding_model.embedding_size

    def __get_embed_from_model(self, model: Iterable[Iterable[float]]) -> list[float]:
        return [float(value) for value in list(model)[0]]

    def embed_document_chunks(
        self, document_chunks: DocumentChunks
    ) -> DocumentChunksEmbedding:
        embeddings: DocumentChunksEmbedding = []

        for chunk in document_chunks:
            embedding = self.__get_embed_from_model(
                self.embedding_model.embed([chunk.text])
            )

            embeddings.append(
                DocumentChunkEmbedding(
                    embedding=embedding,
                    chunk=chunk,
                )
            )

        return embeddings

    def embed_text(self, text: str) -> list[float]:
        return self.__get_embed_from_model(self.embedding_model.embed([text]))
