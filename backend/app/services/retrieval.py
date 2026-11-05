from collections import Counter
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
        # Le opzioni sono validate una sola volta, prima di calcolare gli embedding.
        options = RetrievalOptions(
            top_k=top_k, score_threshold=score_threshold, rerank=rerank
        )
        reranker = self.reranker_service if options.rerank else None

        # Il reranker valuta più candidati, ma restituisce solo i migliori top_k.
        candidates_k = options.top_k * (
            RERANK_CANDIDATE_FACTOR if reranker is not None else 1
        )
        chunks = self.document_repository.search(
            embedding=self.embedding_service.embed(query),
            top_k=candidates_k,
            score_threshold=options.score_threshold,
        )

        if reranker is None:
            return chunks
        return reranker.rerank(query, chunks, top_n=options.top_k)

    def expand_parent_context(
        self, chunks: DocumentRetrievedChunks
    ) -> DocumentRetrievedChunks:
        ranked = {chunk.chunk_id: chunk for chunk in chunks}
        parent_hits = Counter(
            chunk.parent_id for chunk in ranked.values() if chunk.parent_id is not None
        )
        # The first qualifying parent contains the highest-ranked matching leaf.
        parent_id = next(
            (parent for parent, hits in parent_hits.items() if hits >= 2), None
        )
        if parent_id is None:
            return chunks

        parent = self.document_repository.get_parent_chunks([parent_id]).get(parent_id)
        if parent is None:
            return chunks

        first_hit = next(
            i for i, chunk in enumerate(chunks) if chunk.parent_id == parent_id
        )
        return [
            *chunks[:first_hit],
            parent,
            *(
                chunk
                for chunk in chunks[first_hit + 1 :]
                if chunk.parent_id != parent_id
            ),
        ]

    def list_documents(self) -> DocumentSummaries:
        return self.document_repository.list_documents()

    def get_page(self, page_id: UUID) -> DocumentPageDetails | None:
        return self.document_repository.get_page_details(page_id)
