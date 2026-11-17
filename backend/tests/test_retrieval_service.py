from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models.retrieval import RetrievalMode
from app.services.retrieval import RetrievalService
from tests.helpers import make_chunk


def _make_service(with_reranker: bool = True):
    embedding = Mock()
    embedding.embed.return_value = [0.2, 0.8]
    repository = Mock()
    repository.search.return_value = ["primo", "secondo"]
    reranker = Mock() if with_reranker else None
    if reranker is not None:
        reranker.rerank.return_value = ["secondo", "primo"]

    service = RetrievalService(embedding, repository, reranker)
    return service, embedding, repository, reranker


def test_retrieve_without_reranking_uses_requested_limit():
    service, embedding, repository, reranker = _make_service()

    result = service.retrieve("domanda", top_k=3, score_threshold=0.3)

    assert result == ["primo", "secondo"]
    embedding.embed.assert_called_once_with("domanda")
    repository.search.assert_called_once_with(
        embedding=[0.2, 0.8], top_k=3, score_threshold=0.3
    )
    reranker.rerank.assert_not_called()


def test_reranking_uses_extra_candidates_but_returns_top_k():
    service, _, repository, reranker = _make_service()

    result = service.retrieve("domanda", top_k=4, rerank=True)

    assert result == ["secondo", "primo"]
    repository.search.assert_called_once_with(
        embedding=[0.2, 0.8], top_k=8, score_threshold=0.5
    )
    reranker.rerank.assert_called_once_with("domanda", ["primo", "secondo"], top_n=4)


def test_reranking_falls_back_to_vector_search_if_not_configured():
    service, _, repository, _ = _make_service(with_reranker=False)

    assert service.retrieve("domanda", top_k=2, rerank=True) == ["primo", "secondo"]
    assert repository.search.call_args.kwargs["top_k"] == 2


def test_graph_mode_never_initializes_the_vector_models():
    graph = Mock()
    chunk = make_chunk("Verified graph evidence")
    graph.retrieve.return_value = ([chunk], None)
    embedding_factory = Mock(spec=lambda: None)
    service = RetrievalService(
        None, Mock(), graph_retrieval=graph, embedding_factory=embedding_factory
    )

    result = service.retrieve_mode("question", RetrievalMode.GRAPH)

    assert result.chunks == [chunk]
    assert result.channels == {chunk.chunk_id: ["graph"]}
    embedding_factory.assert_not_called()


def test_graph_hints_and_candidates_do_not_initialize_vector_models():
    from app.knowledge_graph.graph_retrieval import GraphRetrievalResult

    chunk = make_chunk("Evidence")

    class ScopedGraph:
        def candidate_entities(self, query):
            return ["candidate"]

        def resolve_seed_ids(self, query, entity_ids=()):
            return tuple(entity_ids)

        def retrieve_detailed(self, query, top_k, *, entity_ids=(), intent="search"):
            return GraphRetrievalResult([chunk], None, tuple(entity_ids))

    embedding, reranker = Mock(), Mock()
    service = RetrievalService(
        None,
        Mock(),
        graph_retrieval=ScopedGraph(),
        embedding_factory=embedding,
        reranker_factory=reranker,
    )
    assert service.graph_candidates("question") == ["candidate"]
    assert service.graph_seed_ids("question", ["urn:entity"]) == ("urn:entity",)
    result = service.retrieve_mode(
        "question",
        RetrievalMode.GRAPH,
        entity_ids=["urn:entity"],
        intent="definition",
        rerank=True,
    )
    assert result.matched_entity_ids == ("urn:entity",)
    assert result.chunks == [chunk]
    embedding.assert_not_called()
    reranker.assert_not_called()
    service.graph_retrieval = object()
    assert service.graph_candidates("question") == []
    assert service.graph_seed_ids("question") == ()


@pytest.mark.parametrize("failure", [None, "graph_incompatible"])
def test_empty_or_incompatible_graph_never_initializes_vector_models(
    monkeypatch, failure
):
    from rdflib import Graph
    from sqlalchemy import create_engine

    from app.knowledge_graph.graph_retrieval import GraphRetrieval
    from app.knowledge_graph.repository import GraphRepository, GraphScopeUnavailable

    def load(*args, **kwargs):
        if failure:
            raise GraphScopeUnavailable(failure)
        return Graph()

    monkeypatch.setattr(GraphRepository, "load_corpus", load)
    embedding, reranker = Mock(), Mock()
    graph = GraphRetrieval(create_engine("sqlite://"), max_bytes=1000, hops=1)
    service = RetrievalService(
        None,
        Mock(),
        graph_retrieval=graph,
        embedding_factory=embedding,
        reranker_factory=reranker,
    )
    assert service.graph_candidates("question") == []
    result = service.retrieve_mode(
        "question", RetrievalMode.GRAPH, entity_ids=["urn:foreign"], rerank=True
    )
    assert result.graph_status == (failure or "not_indexed")
    assert result.matched_entity_ids == ()
    embedding.assert_not_called()
    reranker.assert_not_called()


def test_hybrid_fuses_duplicate_chunk_once_and_reports_vector_fallback():
    service, _, repository, _ = _make_service(with_reranker=False)
    graph = Mock()
    service.graph_retrieval = graph
    first, shared, third = map(make_chunk, ("first", "shared", "third"))
    repository.search.return_value = [first, shared, first]
    graph.retrieve.return_value = ([third, shared], None)

    fused = service.retrieve_mode("question", RetrievalMode.HYBRID, top_k=3)
    assert fused.chunks[0].chunk_id == shared.chunk_id
    assert len(fused.chunks) == 3
    assert fused.channels[shared.chunk_id] == ["vector", "graph"]
    graph.retrieve.return_value = ([], "not_indexed")
    fallback = service.retrieve_mode("question", RetrievalMode.HYBRID)
    assert fallback.effective_mode == RetrievalMode.VECTOR
    assert fallback.graph_status == "not_indexed"


def test_repeated_sibling_hits_promote_one_parent_at_first_hit():
    service, _, repository, _ = _make_service()
    parent_id = uuid4()
    other_parent_id = uuid4()
    first = make_chunk("Inizio.").model_copy(update={"parent_id": parent_id})
    second = make_chunk("Continuazione.").model_copy(update={"parent_id": parent_id})
    parent = make_chunk(
        "Inizio. Continuazione. Contesto aggiuntivo.", score=0.0
    ).model_copy(update={"chunk_id": parent_id})
    other_first = make_chunk("Altro paragrafo.").model_copy(
        update={"parent_id": other_parent_id}
    )
    other_second = make_chunk("Altro dettaglio.").model_copy(
        update={"parent_id": other_parent_id}
    )
    repository.get_parent_chunks.return_value = {parent_id: parent}

    result = service.expand_parent_context([second, other_first, first, other_second])

    assert result == [parent, other_first, other_second]
    repository.get_parent_chunks.assert_called_once_with([parent_id])


def test_single_sibling_hit_keeps_only_the_retrieved_leaves():
    service, _, repository, _ = _make_service()
    leaf = make_chunk("Un passaggio.").model_copy(update={"parent_id": uuid4()})
    legacy = make_chunk("Un altro passaggio.")

    assert service.expand_parent_context([leaf, legacy]) == [leaf, legacy]
    repository.get_parent_chunks.assert_not_called()


@pytest.mark.parametrize(
    "params",
    [
        {"top_k": 0},
        {"top_k": 51},
        {"score_threshold": -1.1},
        {"score_threshold": 1.1},
    ],
)
def test_invalid_options_are_rejected_before_embedding(params):
    service, embedding, repository, _ = _make_service()

    with pytest.raises(ValidationError):
        service.retrieve("domanda", **params)

    embedding.embed.assert_not_called()
    repository.search.assert_not_called()
