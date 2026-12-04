# Il servizio combina le modalità di recupero e comunica la modalità effettiva quando il
# grafo non è utilizzabile.

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal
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

if TYPE_CHECKING:
    from ..knowledge_graph.graph_retrieval import GraphPath

# Con il reranker si recuperano più candidati del necessario e poi si tengono
# i migliori `top_k` secondo il cross-encoder.
RERANK_CANDIDATE_FACTOR = 2

type RankedChannel = Literal["vector", "graph", "lexical"]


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
    # None indica che l'adattatore non ha riportato i seed usati dal grafo.
    matched_entity_ids: tuple[str, ...] | None = None
    experimental_channels: dict[UUID, list[RankedChannel]] = field(default_factory=dict)
    graph_paths: tuple[GraphPath, ...] = ()
    graph_result_count: int = 0
    graph_query_status: str | None = None

    @property
    def evidence_mode(self) -> str:
        if not self.chunks:
            return "no_evidence"
        channels = {
            channel
            for ranking in (self.experimental_channels or self.channels).values()
            for channel in ranking
        }
        return (
            "hybrid"
            if len(channels) > 1
            else next(iter(channels), self.effective_mode.value)
        )


# La fusione usa la posizione in classifica perché i punteggi di origine hanno scale
# diverse.
def _fuse(
    rankings: Sequence[tuple[RankedChannel, DocumentRetrievedChunks]], top_k: int
) -> tuple[DocumentRetrievedChunks, dict[UUID, list[RankedChannel]]]:
    scores: dict[UUID, float] = {}
    chunks: dict[UUID, DocumentRetrievedChunk] = {}
    channels: dict[UUID, list[RankedChannel]] = {}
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
    return (
        [
            chunks[chunk_id].model_copy(update={"score": scores[chunk_id]})
            for chunk_id in best
        ],
        {chunk_id: channels[chunk_id] for chunk_id in best},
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
        partial_graph_retrieval: GraphRetrieval | None = None,
    ):
        self.get_embedding = embedding_factory or (lambda: embedding_service)
        self.document_repository = document_repository
        self.get_reranker = reranker_factory or (lambda: reranker_service)
        self.graph_retrieval = graph_retrieval
        self.partial_graph_retrieval = partial_graph_retrieval
        self.collection_id = getattr(document_repository, "collection_id", None)

    def _graph_for_mode(self, mode: RetrievalMode) -> GraphRetrieval | None:
        if mode == RetrievalMode.VECTOR:
            return None
        if mode == RetrievalMode.HYBRID and self.partial_graph_retrieval is not None:
            return self.partial_graph_retrieval
        return self.graph_retrieval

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
        lexical: bool = False,
        rerank_after_fusion: bool = False,
        candidate_k: int | None = None,
    ) -> RetrievalOutcome:
        options = RetrievalOptions(
            top_k=top_k, score_threshold=score_threshold, rerank=rerank
        )
        is_hybrid = mode == RetrievalMode.HYBRID
        experimental = is_hybrid and (
            lexical or rerank_after_fusion or candidate_k is not None
        )
        if (
            experimental
            and candidate_k is not None
            and not (
                options.top_k <= candidate_k <= RERANK_CANDIDATE_FACTOR * options.top_k
            )
        ):
            raise ValueError(
                "Internal candidate limit must be between top_k and twice top_k."
            )
        collection_k = (
            (candidate_k or options.top_k * RERANK_CANDIDATE_FACTOR)
            if experimental
            else options.top_k
        )
        graph: DocumentRetrievedChunks = []
        status = None
        graph_query_status = None
        matched: tuple[str, ...] | None = () if mode == RetrievalMode.VECTOR else None
        paths: tuple[GraphPath, ...] = ()
        if mode != RetrievalMode.VECTOR:
            retrieval = self._graph_for_mode(mode)
            if retrieval is None:
                status = "graph_unavailable"
                matched = ()
            elif callable(getattr(type(retrieval), "retrieve_detailed", None)):
                leaf_options = (
                    {"preserve_leaves": True}
                    if experimental and isinstance(retrieval, GraphRetrieval)
                    else {}
                )
                detailed = retrieval.retrieve_detailed(
                    query,
                    collection_k,
                    entity_ids=entity_ids,
                    intent=intent,
                    **leaf_options,
                )
                graph, status = detailed.chunks, detailed.status
                matched = getattr(detailed, "matched_entity_ids", None)
                paths = getattr(detailed, "paths", ())
                graph_query_status = getattr(detailed, "query_status", None)
            elif callable(getattr(retrieval, "retrieve", None)):
                graph, status = retrieval.retrieve(query, collection_k)
            else:
                status = "graph_unavailable"
        vector: DocumentRetrievedChunks = []
        lexical_chunks: DocumentRetrievedChunks = []
        if experimental:
            vector = self._vector_candidates(
                query, collection_k, options.score_threshold
            )
            if options.rerank and not rerank_after_fusion and vector:
                reranker = self.get_reranker()
                if reranker is not None:
                    vector = reranker.rerank(query, vector, top_n=collection_k)
            if lexical:
                lexical_chunks = self.document_repository.search_lexical(
                    query, top_k=collection_k
                )
        elif mode != RetrievalMode.GRAPH:
            vector = self.retrieve(
                query, options.top_k, options.score_threshold, options.rerank
            )

        rankings: list[tuple[RankedChannel, DocumentRetrievedChunks]] = [
            ("vector", vector),
            ("graph", graph),
            ("lexical", lexical_chunks),
        ]
        if is_hybrid and graph and not experimental and status != "partial_coverage":
            status = None if vector else "no_vector_evidence"

        if lexical_chunks or (graph and vector):
            effective_mode = RetrievalMode.HYBRID
        elif graph or mode == RetrievalMode.GRAPH:
            effective_mode = RetrievalMode.GRAPH
        else:
            effective_mode = RetrievalMode.VECTOR

        if experimental or (graph and vector):
            chunks, ranked_channels = _fuse(rankings, collection_k)
        else:
            channel, chunks = ("graph", graph) if graph else ("vector", vector)
            ranked_channels = {chunk.chunk_id: [channel] for chunk in chunks}

        if experimental and rerank_after_fusion and options.rerank and chunks:
            reranker = self.get_reranker()
            if reranker is not None:
                chunks = reranker.rerank(query, chunks, top_n=options.top_k)
        chunks = chunks[: options.top_k]
        selected_ids = {chunk.chunk_id for chunk in chunks}
        public_channels: dict[UUID, list[RetrievalChannel]] = {}
        for chunk in chunks:
            public = [
                channel
                for channel in ranked_channels[chunk.chunk_id]
                if channel != "lexical"
            ]
            if public:
                public_channels[chunk.chunk_id] = public

        return RetrievalOutcome(
            chunks=chunks,
            effective_mode=effective_mode,
            graph_status=status,
            channels=public_channels,
            matched_entity_ids=matched,
            experimental_channels={
                chunk.chunk_id: ranked_channels[chunk.chunk_id] for chunk in chunks
            }
            if experimental
            else {},
            graph_paths=tuple(
                restricted
                for path in paths
                if (restricted := path.restrict(selected_ids)) is not None
            ),
            graph_result_count=len(graph),
            graph_query_status=graph_query_status,
        )

    def graph_coverage(
        self, *, mode: RetrievalMode = RetrievalMode.GRAPH
    ) -> dict[str, int | str] | None:
        graph = self._graph_for_mode(mode)
        return graph.coverage() if isinstance(graph, GraphRetrieval) else None

    def graph_candidates(
        self, query: str, *, mode: RetrievalMode = RetrievalMode.GRAPH
    ):
        graph = self._graph_for_mode(mode)
        if graph is None or not callable(
            getattr(type(graph), "candidate_entities", None)
        ):
            return []
        return graph.candidate_entities(query)

    def graph_seed_ids(
        self,
        query: str,
        entity_ids: Sequence[str] = (),
        *,
        mode: RetrievalMode = RetrievalMode.GRAPH,
    ) -> tuple[str, ...]:
        graph = self._graph_for_mode(mode)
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
        # Il reranker valuta più candidati, ma restituisce solo i migliori top_k.
        candidates_k = options.top_k * (
            RERANK_CANDIDATE_FACTOR if reranker is not None else 1
        )
        chunks = self._vector_candidates(query, candidates_k, options.score_threshold)

        if reranker is None:
            return chunks
        return reranker.rerank(query, chunks, top_n=options.top_k)

    def _vector_candidates(
        self, query: str, top_k: int, score_threshold: float
    ) -> DocumentRetrievedChunks:
        embedding = self.get_embedding()
        if embedding is None:
            raise RuntimeError("Vector retrieval requires an embedding service.")
        return self.document_repository.search(
            embedding=embedding.embed(query),
            top_k=top_k,
            score_threshold=score_threshold,
        )

    def expand_parent_context(
        self, chunks: DocumentRetrievedChunks, *, preserve_leaves: bool = False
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
        if preserve_leaves:
            return [*chunks, parent] if parent.chunk_id not in ranked else chunks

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
