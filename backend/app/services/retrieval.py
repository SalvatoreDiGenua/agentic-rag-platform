from uuid import UUID
from pydantic import BaseModel, Field

from ..models.document import (
    DocumentPageDetails,
    DocumentRetrievedChunks,
    DocumentSummaries,
)
from ..repositories.document.repository import DocumentRepository
from ..services.embedding import EmbeddingService
from .reranker import RerankerService

# Con il reranker si recuperano più candidati del necessario e poi si tengono
# i migliori `top_k` secondo il cross-encoder.
RERANK_CANDIDATE_FACTOR = 2


class RetrievalOptions(BaseModel):
    top_k: int = Field(default=10, ge=1, le=50)
    score_threshold: float = Field(default=0.5, ge=-1, le=1)
    rerank: bool = False



class RetrievalService:

    def __init__(
        self,
        embedding_service: EmbeddingService,
        document_repository: DocumentRepository,
        reranker_service: RerankerService | None = None,
    ):
        self.embedding_service = embedding_service
        self.document_repository = document_repository
        self.reranker_service = reranker_service

    def retrieve(
        self,
        query: str,
        top_k: int = 10,
        score_threshold: float = 0.5,
        rerank: bool = False,
    ) -> DocumentRetrievedChunks:
        options = RetrievalOptions(top_k=top_k, score_threshold=score_threshold, rerank=rerank)
        top_k, score_threshold, rerank = options.top_k, options.score_threshold, options.rerank
        embedding = self.embedding_service.embed(query)

        use_reranker = rerank and self.reranker_service is not None
        candidates_k = top_k * RERANK_CANDIDATE_FACTOR if use_reranker else top_k

        chunks = self.document_repository.search(
            embedding=embedding,
            top_k=candidates_k,
            score_threshold=score_threshold,
        )

        if use_reranker and self.reranker_service is not None:
            return self.reranker_service.rerank(query, chunks, top_n=top_k)

        return chunks

    def list_documents(self) -> DocumentSummaries:
        return self.document_repository.list_documents()

    def get_page(self, page_id: UUID) -> DocumentPageDetails | None:
        return self.document_repository.get_page_details(page_id)
