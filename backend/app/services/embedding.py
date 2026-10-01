from fastembed import TextEmbedding
from ..models.document import DocumentChunks


class EmbeddingService:

    def __init__(self, embedding_model: TextEmbedding):
        self.embedding_model = embedding_model

    def embed(self, document_chunks: DocumentChunks) -> list[dict[str, object]]:
        embeddings: list[dict[str, object]] = []
        for chunk in document_chunks:
            embedding = list(self.embedding_model.embed([chunk.text]))[0]
            embeddings.append(
                {
                    "embedding": [float(value) for value in embedding],
                    "chunk": chunk,
                }
            )

        return embeddings
