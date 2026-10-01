from fastembed import TextEmbedding
from ..models.document import (
    DocumentChunks,
    DocumentChunkEmbedding,
    DocumentChunksEmbedding,
)


class EmbeddingService:

    def __init__(self, embedding_model: TextEmbedding):
        self.embedding_model = embedding_model

    def embed_document_chunks(
        self, document_chunks: DocumentChunks
    ) -> DocumentChunksEmbedding:
        embeddings: DocumentChunksEmbedding = []
        for chunk in document_chunks:
            embedding = list(self.embedding_model.embed([chunk.text]))[0]
            embeddings.append(
                DocumentChunkEmbedding(
                    embedding=[float(value) for value in embedding],
                    chunk=chunk,
                )
            )

        return embeddings

    def embed_text(self, text: str) -> list[float]:
        embedding = list(self.embedding_model.embed([text]))[0]
        return [float(value) for value in embedding]
