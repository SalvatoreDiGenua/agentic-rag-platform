# I giudici simulati consentono di verificare schema strutturato, numerazione delle
# fonti e recupero dopo errori transitori del provider.

import json
from unittest.mock import Mock, call

import httpx
import pytest
from langchain_openai import ChatOpenAI
from pydantic import ValidationError

from app.config import Settings
from app.dependencies import validation
from app.models.validation import RelevanceGrade
from app.services import open_ai_model
from tests.helpers import make_chunk, make_validation_service


def test_grade_relevance_discards_invalid_and_duplicate_numbers():
    chunks = [make_chunk("a"), make_chunk("b")]
    service = make_validation_service(
        grade=RelevanceGrade(
            relevant_chunk_numbers=[2, 2, 0, 7, 1],
            covers_question=False,
            missing_aspects=["tempi di consegna"],
        )
    )

    grade = service.grade_relevance("domanda?", chunks)

    assert grade.relevant_chunk_numbers == [1, 2]
    assert grade.covers_question is False
    assert grade.missing_aspects == ["tempi di consegna"]


def test_from_model_uses_function_calling_for_structured_judges():
    from app.models.validation import GroundingVerdict
    from app.services.validation import ValidationService

    model = Mock()

    ValidationService.from_model(model)

    assert model.with_structured_output.call_args_list == [
        call(RelevanceGrade, method="function_calling"),
        call(GroundingVerdict, method="function_calling"),
    ]


def test_grounding_rejects_a_missing_structured_verdict():
    from app.services.validation import ValidationService

    checker = Mock()
    checker.invoke.return_value = None
    with pytest.raises(ValidationError):
        ValidationService(Mock(), checker).check_grounding(
            "Risposta.", [make_chunk("Risposta.")]
        )


@pytest.mark.parametrize("grounding_effort", [None, "low"])
def test_grounding_recovers_a_transient_gateway_error(monkeypatch, grounding_effort):
    monkeypatch.delenv("GROUNDING_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("GROUNDING_MODEL", raising=False)
    monkeypatch.delenv("GROUNDING_REASONING_EFFORT", raising=False)
    settings = Settings(
        _env_file=None,
        EMBEDDING_MODEL="test",
        OMNIROUTE_URL="http://test",
        OMNIROUTE_API_KEY="test",
        OMNIROUTE_MODEL="test",
        OPEN_AI_URL="http://test/v1",
        POSTGRES_HOST="test",
        POSTGRES_PORT=5432,
        POSTGRES_DB="test",
        POSTGRES_USER="test",
        POSTGRES_PASSWORD="test",
        LLM_REASONING_EFFORT="medium",
        GROUNDING_REASONING_EFFORT=grounding_effort,
    )
    requests = []
    claim = "Il preavviso è di trenta giorni."

    def gateway(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(503, json={"error": "temporarily unavailable"})
        name = json.loads(request.content)["tools"][0]["function"]["name"]
        verdict = {
            "grounded": True,
            "supported_claims": [{"claim": claim, "evidence_numbers": [1]}],
        }
        return httpx.Response(
            200,
            json={
                "id": "completion",
                "created": 0,
                "model": "test",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "tool_calls": [
                                {
                                    "id": "verdict",
                                    "type": "function",
                                    "function": {
                                        "name": name,
                                        "arguments": json.dumps(verdict),
                                    },
                                }
                            ],
                        },
                    }
                ],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(gateway)) as client:
        monkeypatch.setattr(validation, "get_settings", lambda: settings)
        monkeypatch.setattr(open_ai_model, "get_settings", lambda: settings)
        monkeypatch.setattr(
            open_ai_model,
            "ChatOpenAI",
            lambda **kwargs: ChatOpenAI(http_client=client, **kwargs),
        )
        validation.get_grounding_model.cache_clear()
        open_ai_model.get_open_ai_model.cache_clear()
        try:
            model = validation.get_grounding_model()
            service = validation.get_validation_service(model, open_ai_model=model)
            verdict = service.check_grounding(claim, [make_chunk(claim)])
        finally:
            validation.get_grounding_model.cache_clear()
            open_ai_model.get_open_ai_model.cache_clear()

    assert len(requests) == 2
    assert requests[0].extensions["timeout"]["read"] == 120
    assert json.loads(requests[0].content)["reasoning_effort"] == (
        grounding_effort or "medium"
    )
    assert settings.llm_reasoning_effort == "medium"
    assert verdict.grounded
    assert verdict.supported_claims[0].evidence_numbers == [1]
    assert settings.grounding_timeout_seconds is None
