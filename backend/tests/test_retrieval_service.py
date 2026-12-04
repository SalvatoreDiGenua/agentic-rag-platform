# I sostituti consentono di osservare la profondità dei candidati, il limite restituito
# e quali dipendenze vengono attivate da ciascuna modalità di ricerca.

from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models.retrieval import RetrievalMode
from app.services.retrieval import RetrievalService
from tests.helpers import graph_corpus, make_chunk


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
    repository, reranker_factory = Mock(), Mock()
    service = RetrievalService(
        None,
        repository,
        graph_retrieval=graph,
        embedding_factory=embedding_factory,
        reranker_factory=reranker_factory,
    )

    result = service.retrieve_mode(
        "question",
        RetrievalMode.GRAPH,
        rerank=True,
        lexical=True,
        rerank_after_fusion=True,
    )

    assert result.chunks == [chunk]
    assert result.channels == {chunk.chunk_id: ["graph"]}
    embedding_factory.assert_not_called()
    reranker_factory.assert_not_called()
    repository.search_lexical.assert_not_called()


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
        return graph_corpus(Graph())

    monkeypatch.setattr(GraphRepository, "load_corpus_with_coverage", load)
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


@pytest.mark.parametrize("with_vector", [True, False])
def test_hybrid_uses_nine_current_snapshots_while_graph_is_strict(
    monkeypatch, with_vector
):
    from types import SimpleNamespace

    from rdflib import Graph, Literal, URIRef
    from sqlalchemy import create_engine

    from app.knowledge_graph.graph_retrieval import GraphRetrieval
    from app.knowledge_graph.rdf import KG
    from app.knowledge_graph.repository import GraphRepository, GraphScopeUnavailable

    graph_chunk = make_chunk("Bicycle graph evidence")
    vector_chunk = make_chunk("Bicycle vector evidence")
    rdf = Graph()
    rdf.add((URIRef("urn:proof"), KG.sourceDocument, Literal("source")))

    def load(_, *, allow_partial, **kwargs):
        if not allow_partial:
            raise GraphScopeUnavailable("graph_incompatible")
        return SimpleNamespace(
            graph=rdf,
            indexed_documents=9,
            evidence_documents=9,
            total_documents=10,
            ontology_version="current",
        )

    monkeypatch.setattr(
        GraphRepository, "load_corpus_with_coverage", load, raising=False
    )
    monkeypatch.setattr(
        "app.knowledge_graph.graph_retrieval.search_evidence",
        lambda *args, **kwargs: [graph_chunk],
    )
    monkeypatch.setattr(
        "app.knowledge_graph.graph_retrieval._supported_chunks",
        lambda *args: {graph_chunk.chunk_id: (graph_chunk, [])},
    )
    engine = create_engine("sqlite://")
    service, _, repository, _ = _make_service(with_reranker=False)
    service = RetrievalService(
        service.get_embedding(),
        repository,
        graph_retrieval=GraphRetrieval(engine, max_bytes=1024, hops=1),
        partial_graph_retrieval=GraphRetrieval(
            engine, max_bytes=1024, hops=1, allow_partial=True
        ),
    )
    repository.search.return_value = [vector_chunk] if with_vector else []

    hybrid = service.retrieve_mode("Bicycle", RetrievalMode.HYBRID)
    strict = service.retrieve_mode("Bicycle", RetrievalMode.GRAPH)

    assert hybrid.graph_status == "partial_coverage"
    assert graph_chunk.chunk_id in hybrid.channels
    assert strict.chunks == []
    assert strict.graph_status == "graph_incompatible"


def test_hybrid_reranks_one_bounded_pool_of_distinct_leaves():
    service, _, repository, reranker = _make_service()
    shared = make_chunk("matched in all channels")
    vector = [shared] + [make_chunk(f"vector {i}") for i in range(60)]
    graph = [shared] + [make_chunk(f"graph {i}") for i in range(60)]
    lexical = [shared, shared] + [make_chunk(f"lexical {i}") for i in range(60)]
    service.graph_retrieval = Mock()
    service.graph_retrieval.retrieve.return_value = (graph, None)
    repository.search.return_value = vector
    repository.search_lexical.return_value = lexical
    reranker.rerank.side_effect = lambda query, chunks, top_n: chunks[:top_n]

    outcome = service.retrieve_mode(
        "question",
        RetrievalMode.HYBRID,
        top_k=50,
        rerank=True,
        lexical=True,
        rerank_after_fusion=True,
    )

    repository.search.assert_called_once_with(
        embedding=[0.2, 0.8], top_k=100, score_threshold=0.5
    )
    repository.search_lexical.assert_called_once_with("question", top_k=100)
    service.graph_retrieval.retrieve.assert_called_once_with("question", 100)
    reranker.rerank.assert_called_once()
    _, pool = reranker.rerank.call_args.args
    assert len({chunk.chunk_id for chunk in pool}) == len(pool) == 100
    assert len(outcome.chunks) == 50
    assert outcome.chunks[0].chunk_id == shared.chunk_id
    assert outcome.chunks[0].score == pytest.approx(3 / 61)
    assert outcome.channels[shared.chunk_id] == ["vector", "graph"]
    assert outcome.experimental_channels[shared.chunk_id] == [
        "vector",
        "graph",
        "lexical",
    ]


def test_hybrid_without_graph_or_reranker_fuses_vector_and_lexical():
    service, _, repository, _ = _make_service(with_reranker=False)
    vector, lexical, shared = map(make_chunk, ("vector", "lexical", "shared"))
    repository.search.return_value = [vector, shared]
    repository.search_lexical.return_value = [lexical, shared]

    outcome = service.retrieve_mode(
        "question",
        RetrievalMode.HYBRID,
        top_k=2,
        rerank=True,
        lexical=True,
        rerank_after_fusion=True,
    )

    assert outcome.chunks[0].chunk_id == shared.chunk_id
    assert outcome.experimental_channels[shared.chunk_id] == ["vector", "lexical"]
    assert outcome.effective_mode == RetrievalMode.HYBRID
    assert outcome.graph_status == "graph_unavailable"


@pytest.mark.parametrize("with_evidence", [True, False])
def test_lexical_only_and_empty_outcomes_use_internal_diagnostics(with_evidence):
    service, _, repository, reranker = _make_service()
    leaf = make_chunk("lexical evidence")
    repository.search.return_value = []
    repository.search_lexical.return_value = [leaf] if with_evidence else []
    reranker.rerank.side_effect = lambda query, chunks, top_n: chunks[:top_n]

    outcome = service.retrieve_mode(
        "question",
        RetrievalMode.HYBRID,
        rerank=True,
        lexical=True,
        rerank_after_fusion=True,
    )

    assert outcome.graph_status == "graph_unavailable"
    assert outcome.channels == {}
    if with_evidence:
        assert [chunk.chunk_id for chunk in outcome.chunks] == [leaf.chunk_id]
        assert outcome.experimental_channels == {leaf.chunk_id: ["lexical"]}
        assert outcome.evidence_mode == "lexical"
        reranker.rerank.assert_called_once()
    else:
        assert outcome.chunks == []
        assert outcome.experimental_channels == {}
        assert outcome.evidence_mode == "no_evidence"
        reranker.rerank.assert_not_called()


def test_lexical_failures_propagate():
    service, _, repository, _ = _make_service()
    repository.search.return_value = []
    repository.search_lexical.side_effect = RuntimeError("database unavailable")

    with pytest.raises(RuntimeError, match="database unavailable"):
        service.retrieve_mode("question", RetrievalMode.HYBRID, lexical=True)


def test_lexical_variant_keeps_reranking_in_the_vector_branch():
    service, _, repository, reranker = _make_service()
    vector, shared, lexical = map(make_chunk, ("vector", "shared", "lexical"))
    repository.search.return_value = [vector, shared]
    repository.search_lexical.return_value = [shared, lexical]
    reranker.rerank.side_effect = lambda query, chunks, top_n: chunks[::-1][:top_n]

    outcome = service.retrieve_mode(
        "question", RetrievalMode.HYBRID, top_k=2, rerank=True, lexical=True
    )

    assert outcome.chunks[0].chunk_id == shared.chunk_id
    assert outcome.experimental_channels[shared.chunk_id] == ["vector", "lexical"]
    reranker.rerank.assert_called_once_with("question", [vector, shared], top_n=4)


def test_experimental_parent_context_keeps_leaf_ids_and_spans():
    from app.models.document import DocumentSourceSpan

    service, _, repository, _ = _make_service()
    parent = make_chunk("Supplementary context")
    first, second = map(make_chunk, ("First citation.", "Second citation."))
    leaves = [
        chunk.model_copy(
            update={
                "parent_id": parent.chunk_id,
                "source_spans": [
                    DocumentSourceSpan(
                        page_id=chunk.page_id,
                        page_number=1,
                        start_offset=3,
                        end_offset=3 + len(chunk.text),
                        text=chunk.text,
                    )
                ],
            }
        )
        for chunk in (first, second)
    ]
    repository.get_parent_chunks.return_value = {parent.chunk_id: parent}

    assert service.expand_parent_context(leaves, preserve_leaves=True) == [
        *leaves,
        parent,
    ]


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
