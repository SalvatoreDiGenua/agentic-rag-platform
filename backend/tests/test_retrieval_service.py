from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.services.retrieval import RetrievalService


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
    reranker.rerank.assert_called_once_with(
        "domanda", ["primo", "secondo"], top_n=4
    )


def test_reranking_falls_back_to_vector_search_if_not_configured():
    service, _, repository, _ = _make_service(with_reranker=False)

    assert service.retrieve("domanda", top_k=2, rerank=True) == [
        "primo", "secondo"
    ]
    assert repository.search.call_args.kwargs["top_k"] == 2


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
