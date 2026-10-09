from ..models.document import DocumentRetrievedChunks
from ..repositories.document.repository import DocumentRepository
from ..services.embedding import EmbeddingService


class RetrievalService:

    def __init__(
        self,
        embedding_service: EmbeddingService,
        document_repository: DocumentRepository,
    ):
        self.embedding_service = embedding_service
        self.document_repository = document_repository

    def retrieve(
        self, query: str, top_k: int = 10, score_threshold: float = 0.5
    ) -> DocumentRetrievedChunks:
        embedding = self.embedding_service.embed(query)
        return self.document_repository.search(
            embedding=embedding,
            top_k=top_k,
            score_threshold=score_threshold,
        )
