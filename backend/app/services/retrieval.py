from ..models.document import DocumentRetrievedChunks
from ..repositories.vector import VectorRepository
from ..services.embedding import EmbeddingService


class RetrievalService:

    def __init__(
        self, embedding_service: EmbeddingService, vector_repository: VectorRepository
    ):
        self.embedding_service = embedding_service
        self.vector_repository = vector_repository

    def retrieve(
        self, query: str, top_k: int = 10, score_threshold: float = 0.5
    ) -> DocumentRetrievedChunks:
        embedding = self.embedding_service.embed_text(query)
        return self.vector_repository.search(
            embedding=embedding,
            top_k=top_k,
            score_threshold=score_threshold,
        )
