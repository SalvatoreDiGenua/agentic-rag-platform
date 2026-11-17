from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from ..knowledge_graph.graph_retrieval import GraphRetrieval
from ..models.document import (
    DocumentPageDetails,
    DocumentRetrievedChunk,
    DocumentRetrievedChunks,
    DocumentSummaries,
)
from ..models.retrieval import RetrievalChannel, RetrievalMode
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


@dataclass
class RetrievalOutcome:
    chunks: DocumentRetrievedChunks
    effective_mode: RetrievalMode
    graph_status: str | None = None
    channels: dict[UUID, list[RetrievalChannel]] = field(default_factory=dict)
    matched_entity_ids: tuple[str, ...] = ()


def _fuse(vector: DocumentRetrievedChunks, graph: DocumentRetrievedChunks, top_k: int):
    scores: dict[UUID, float] = {}
    chunks: dict[UUID, DocumentRetrievedChunk] = {}
    channels: dict[UUID, list[RetrievalChannel]] = {}
    rankings: tuple[tuple[RetrievalChannel, DocumentRetrievedChunks], ...] = (
        ("vector", vector),
        ("graph", graph),
    )
    for channel, ranking in rankings:
        unique = {}
        for chunk in ranking:
            unique.setdefault(chunk.chunk_id, chunk)
        for rank, (chunk_id, chunk) in enumerate(unique.items(), 1):
            chunks.setdefault(chunk_id, chunk)
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (60 + rank)
            channels.setdefault(chunk_id, []).append(channel)
    best = sorted(scores, key=lambda chunk_id: (-scores[chunk_id], str(chunk_id)))[
        :top_k
    ]
    return RetrievalOutcome(
        [
            chunks[chunk_id].model_copy(update={"score": scores[chunk_id]})
            for chunk_id in best
        ],
        RetrievalMode.HYBRID,
        channels={chunk_id: channels[chunk_id] for chunk_id in best},
    )


class RetrievalService:
    def __init__(
        self,
        embedding_service: EmbeddingService | None,
        document_repository: DocumentRepository,
        reranker_service: RerankerService | None = None,
        graph_retrieval: GraphRetrieval | None = None,
        *,
        embedding_factory: Callable[[], EmbeddingService] | None = None,
        reranker_factory: Callable[[], RerankerService | None] | None = None,
    ):
        self.get_embedding = embedding_factory or (lambda: embedding_service)
        self.document_repository = document_repository
        self.get_reranker = reranker_factory or (lambda: reranker_service)
        self.graph_retrieval = graph_retrieval
        self.collection_id = getattr(document_repository, "collection_id", None)

    def retrieve_mode(
        self,
        query: str,
        mode: RetrievalMode,
        *,
        top_k: int = 10,
        score_threshold: float = 0.5,
        rerank: bool = False,
        entity_ids: Sequence[str] = (),
        intent: Literal["search", "definition"] = "search",
    ) -> RetrievalOutcome:
        options = RetrievalOptions(
            top_k=top_k, score_threshold=score_threshold, rerank=rerank
        )
        graph: DocumentRetrievedChunks = []
        status = None
        matched: tuple[str, ...] = ()
        if mode != RetrievalMode.VECTOR:
            retrieval = self.graph_retrieval
            if retrieval is None:
                status = "graph_unavailable"
            elif callable(getattr(type(retrieval), "retrieve_detailed", None)):
                detailed = retrieval.retrieve_detailed(
                    query, options.top_k, entity_ids=entity_ids, intent=intent
                )
                graph, status, matched = (
                    detailed.chunks,
                    detailed.status,
                    detailed.matched_entity_ids,
                )
            elif callable(getattr(retrieval, "retrieve", None)):
                graph, status = retrieval.retrieve(query, options.top_k)
            else:
                status = "graph_unavailable"
        if mode == RetrievalMode.GRAPH:
            return RetrievalOutcome(
                graph,
                mode,
                status,
                {chunk.chunk_id: ["graph"] for chunk in graph},
                matched,
            )
        vector = self.retrieve(
            query, options.top_k, options.score_threshold, options.rerank
        )
        if mode == RetrievalMode.HYBRID and graph and vector:
            outcome = _fuse(vector, graph, options.top_k)
            outcome.matched_entity_ids = matched
            return outcome
        if mode == RetrievalMode.HYBRID and graph:
            return RetrievalOutcome(
                graph,
                RetrievalMode.GRAPH,
                "no_vector_evidence",
                {chunk.chunk_id: ["graph"] for chunk in graph},
                matched,
            )
        return RetrievalOutcome(
            vector,
            RetrievalMode.VECTOR,
            status,
            {chunk.chunk_id: ["vector"] for chunk in vector},
            matched,
        )

    def graph_candidates(self, query: str):
        graph = self.graph_retrieval
        if graph is None or not callable(
            getattr(type(graph), "candidate_entities", None)
        ):
            return []
        return graph.candidate_entities(query)

    def graph_seed_ids(
        self, query: str, entity_ids: Sequence[str] = ()
    ) -> tuple[str, ...]:
        graph = self.graph_retrieval
        if graph is None or not callable(
            getattr(type(graph), "resolve_seed_ids", None)
        ):
            return ()
        return graph.resolve_seed_ids(query, entity_ids)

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
        reranker = self.get_reranker() if options.rerank else None
        embedding = self.get_embedding()
        if embedding is None:
            raise RuntimeError("Vector retrieval requires an embedding service.")

        # Il reranker valuta più candidati, ma restituisce solo i migliori top_k.
        candidates_k = options.top_k * (
            RERANK_CANDIDATE_FACTOR if reranker is not None else 1
        )
        chunks = self.document_repository.search(
            embedding=embedding.embed(query),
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
