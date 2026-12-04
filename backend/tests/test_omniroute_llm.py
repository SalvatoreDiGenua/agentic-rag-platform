# Le risposte del gateway sono simulate per verificare sia le opzioni inviate sia quali
# generazioni o blocchi di contenuto diventano la risposta finale.

import json
import traceback

import httpx
import pytest
from openai import APIConnectionError, APIStatusError, APITimeoutError
from pydantic import SecretStr

from app.services.omniroute_llm import OmnirouteLLMService


def completion(content):
    return {
        "id": "completion-test",
        "created": 0,
        "model": "auto/best-coding",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
    }


@pytest.fixture
def gateway(monkeypatch):
    requests = []

    def install(response=None, error=None):
        def dispatch(request):
            requests.append(request)
            if error is not None:
                raise error("gateway unavailable", request=request)
            return httpx.Response(200, json=response or completion("Answer."))

        transport = httpx.MockTransport(dispatch)
        monkeypatch.setattr(httpx.Client, "_transport_for_url", lambda *_: transport)
        return requests

    return install


def service(url="http://gateway.invalid/v1/chat/completions", key="test-key"):
    return OmnirouteLLMService(url, SecretStr(key), "auto/best-coding")


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://gateway.invalid/v1/chat/completions",
        "http://gateway.invalid/custom/completion?route=legacy",
    ],
)
def test_legacy_chat_preserves_explicit_endpoint_and_request_policy(gateway, endpoint):
    requests = gateway()
    assert (
        service(endpoint).generate("System instruction", "Question", 0.3) == "Answer."
    )
    assert len(requests) == 1
    request = requests[0]
    assert str(request.url) == endpoint
    assert request.headers["authorization"] == "Bearer test-key"
    assert request.extensions["timeout"] == {
        "connect": 120.0,
        "read": 120.0,
        "write": 120.0,
        "pool": 120.0,
    }
    payload = json.loads(request.content)
    assert payload["model"] == "auto/best-coding"
    assert payload["temperature"] == 0.3
    assert payload["messages"] == [
        {"role": "system", "content": "System instruction"},
        {"role": "user", "content": "Question"},
    ]
    assert "reasoning_effort" not in payload
    assert "reasoning" not in payload


def test_legacy_chat_returns_ordered_text_from_sdk_content_blocks(gateway):
    gateway(
        completion(
            [
                {"type": "text", "text": "First "},
                {"type": "text", "text": "second."},
            ]
        )
    )
    assert service().generate("System", "Question", 0.3) == "First second."


@pytest.mark.parametrize(
    "message",
    [
        {"role": "assistant", "content": None},
        {"role": "assistant", "content": ""},
        {"role": "assistant"},
        {
            "role": "assistant",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {"url": "https://image.invalid/x.png"},
                }
            ],
        },
    ],
)
def test_legacy_chat_rejects_completions_without_answer_text(gateway, message):
    body = completion("unused")
    body["choices"][0]["message"] = message
    gateway(body)
    with pytest.raises(ValueError):
        service().generate("System", "Question", 0.3)


@pytest.mark.parametrize("choices", [[], None])
def test_legacy_chat_rejects_missing_generations(gateway, choices):
    body = completion("unused")
    if choices is None:
        del body["choices"]
    else:
        body["choices"] = choices
    gateway(body)
    with pytest.raises(ValueError):
        service().generate("System", "Question", 0.3)


@pytest.mark.parametrize("status", [401, 429, 503])
def test_legacy_chat_provider_error_uses_sdk_without_retry(monkeypatch, status):
    requests = []

    def dispatch(request):
        requests.append(request)
        return httpx.Response(status, json={"error": {"message": "unavailable"}})

    transport = httpx.MockTransport(dispatch)
    monkeypatch.setattr(httpx.Client, "_transport_for_url", lambda *_: transport)
    with pytest.raises(APIStatusError):
        service().generate("System", "Question", 0.3)
    assert len(requests) == 1


@pytest.mark.parametrize(
    "transport_error,sdk_error",
    [(httpx.ReadTimeout, APITimeoutError), (httpx.ConnectError, APIConnectionError)],
)
def test_legacy_chat_transport_failure_uses_sdk_without_retry(
    gateway, transport_error, sdk_error
):
    requests = gateway(error=transport_error)
    with pytest.raises(sdk_error):
        service().generate("System", "Question", 0.3)
    assert len(requests) == 1


def test_legacy_chat_rejects_empty_key_without_network(gateway):
    requests = gateway()
    with pytest.raises(RuntimeError, match="not configured"):
        service(key="").generate("System", "Question", 0.3)
    assert requests == []


def test_legacy_chat_error_traceback_does_not_expose_gateway_body(monkeypatch):
    private_body = "private document excerpt and gateway credential"

    def dispatch(request):
        return httpx.Response(401, json={"error": {"message": private_body}})

    transport = httpx.MockTransport(dispatch)
    monkeypatch.setattr(httpx.Client, "_transport_for_url", lambda *_: transport)
    with pytest.raises(APIStatusError) as failure:
        service().generate("System", "Question", 0.3)
    rendered = "".join(traceback.format_exception(failure.value))
    assert private_body not in rendered
    assert failure.value.status_code == 401


def test_legacy_chat_invalid_success_traceback_does_not_expose_gateway_body(gateway):
    private_body = "private excerpt in a malformed success response"
    gateway({"error": {"message": private_body}})
    with pytest.raises(ValueError) as failure:
        service().generate("System", "Question", 0.3)
    assert private_body not in "".join(traceback.format_exception(failure.value))
