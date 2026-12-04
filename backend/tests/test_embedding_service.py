# Il gateway è simulato per controllare la distinzione tra embedding di domanda e di
# passaggio, oltre all'allineamento dei risultati con gli ingressi.

import json

import httpx
import pytest
from pydantic import SecretStr

from app.services.embedding import EmbeddingService

MODEL = "jina-ai/jina-embeddings-v5-text-small"
VECTOR_A = [0.125] * 768
VECTOR_B = [0.25] * 768


def _service(client):
    return EmbeddingService(
        base_url="https://gateway.test/v1/",
        api_key=SecretStr("test-gateway-key"),
        model=MODEL,
        client=client,
    )


def test_query_embedding_sends_jina_query_task():
    def handle(request):
        assert request.method == "POST"
        assert request.url == "https://gateway.test/v1/embeddings"
        assert request.headers["Authorization"] == "Bearer test-gateway-key"
        assert json.loads(request.content) == {
            "model": MODEL,
            "input": ["synthetic question"],
            "task": "retrieval.query",
            "dimensions": 768,
        }
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": VECTOR_A}]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        service = _service(client)
        assert service.vector_size == 768
        assert service.embed("synthetic question") == VECTOR_A


def test_batch_embedding_sends_jina_passage_task_and_uses_response_indices():
    def handle(request):
        assert json.loads(request.content) == {
            "model": MODEL,
            "input": ["first synthetic passage", "second synthetic passage"],
            "task": "retrieval.passage",
            "dimensions": 768,
        }
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": VECTOR_B},
                    {"index": 0, "embedding": VECTOR_A},
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        assert _service(client).embed_many(
            ["first synthetic passage", "second synthetic passage"]
        ) == [VECTOR_A, VECTOR_B]


def test_empty_batch_skips_the_gateway():
    def handle(_request):
        pytest.fail("The gateway received an empty batch")

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        assert _service(client).embed_many([]) == []


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        [{"index": 0, "embedding": VECTOR_A}, {"index": 0, "embedding": VECTOR_B}],
        [{"index": 0, "embedding": VECTOR_A}, {"index": 2, "embedding": VECTOR_B}],
        [{"index": False, "embedding": VECTOR_A}, {"index": 1, "embedding": VECTOR_B}],
        [{"embedding": VECTOR_A}, {"index": 1, "embedding": VECTOR_B}],
        [{"index": 0, "embedding": VECTOR_A[:-1]}, {"index": 1, "embedding": VECTOR_B}],
        [
            {"index": 0, "embedding": ["private provider detail"] + VECTOR_A[1:]},
            {"index": 1, "embedding": VECTOR_B},
        ],
    ],
)
def test_invalid_embedding_data_is_rejected_without_provider_content(data):
    def handle(_request):
        return httpx.Response(200, json={"data": data})

    with (
        httpx.Client(transport=httpx.MockTransport(handle)) as client,
        pytest.raises(ValueError) as error,
    ):
        _service(client).embed_many(["private input", "synthetic input"])
    assert "private" not in str(error.value)


def test_non_finite_embedding_value_is_rejected():
    def handle(_request):
        data = {"data": [{"index": 0, "embedding": [float("inf"), *VECTOR_A[1:]]}]}
        return httpx.Response(200, text=json.dumps(data))

    with (
        httpx.Client(transport=httpx.MockTransport(handle)) as client,
        pytest.raises(ValueError),
    ):
        _service(client).embed("synthetic question")


@pytest.mark.parametrize(
    ("status_code", "exception_type"),
    [
        (408, ConnectionError),
        (429, ConnectionError),
        (502, ConnectionError),
        (401, ValueError),
        (422, ValueError),
    ],
)
def test_http_errors_are_classified_without_provider_content(
    status_code, exception_type
):
    def handle(_request):
        return httpx.Response(status_code, text="private provider detail")

    with (
        httpx.Client(transport=httpx.MockTransport(handle)) as client,
        pytest.raises(exception_type) as error,
    ):
        _service(client).embed("private input")
    assert str(status_code) in str(error.value)
    assert "private" not in str(error.value)
    assert "test-gateway-key" not in str(error.value)


@pytest.mark.parametrize("error_type", [httpx.ReadTimeout, httpx.ConnectError])
def test_network_errors_are_transient_without_transport_details(error_type):
    def handle(request):
        raise error_type("private transport detail", request=request)

    with (
        httpx.Client(transport=httpx.MockTransport(handle)) as client,
        pytest.raises(ConnectionError) as error,
    ):
        _service(client).embed("private input")
    assert "private" not in str(error.value)


def test_invalid_json_is_rejected_without_provider_content():
    def handle(_request):
        return httpx.Response(200, text="private provider detail")

    with (
        httpx.Client(transport=httpx.MockTransport(handle)) as client,
        pytest.raises(ValueError) as error,
    ):
        _service(client).embed("private input")
    assert "private" not in str(error.value)
