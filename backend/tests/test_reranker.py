# Il gateway può riordinare i chunk. Il test controlla che i punteggi originali restino
# associati al chunk e che un errore conservi l'ordine di partenza.

import httpx
import pytest
from pydantic import SecretStr

from app.services.reranker import OmniRouteRerankerService
from tests.helpers import make_chunk


def test_omniroute_reranker_returns_ranked_chunks_with_original_scores():
    first, second = make_chunk("First passage", 0.8), make_chunk("Second passage", 0.4)

    def handle(request):
        import json

        assert str(request.url) == "http://local/v1/rerank"
        assert request.headers["authorization"] == "Bearer test-key"
        assert json.loads(request.content) == {
            "model": "jina-ai/jina-reranker-v2-base-multilingual",
            "query": "question",
            "documents": ["First passage", "Second passage"],
            "top_n": 1,
        }
        return httpx.Response(
            200, json={"results": [{"index": 1, "relevance_score": 0.9}]}
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        reranker = OmniRouteRerankerService(
            client,
            url="http://local/v1/rerank",
            api_key=SecretStr("test-key"),
            model="jina-ai/jina-reranker-v2-base-multilingual",
        )
        assert reranker.rerank("question", [first, second], 1) == [second]
        assert reranker.rerank("question", [first], 1) == [first]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429, json={"error": "gateway body"}),
        httpx.Response(200, json={"results": [{"index": 3, "relevance_score": 0.9}]}),
        httpx.Response(
            200, json={"results": [{"index": 0, "relevance_score": "missing"}]}
        ),
    ],
)
def test_omniroute_reranker_retains_original_order_on_failure(response):
    with httpx.Client(transport=httpx.MockTransport(lambda _: response)) as client:
        reranker = OmniRouteRerankerService(
            client,
            url="http://local/v1/rerank",
            api_key=SecretStr("test-key"),
            model="jina-reranker",
        )
        first, second = make_chunk("First passage"), make_chunk("Second passage")
        assert reranker.rerank("question", [first, second], 1) == [first]
