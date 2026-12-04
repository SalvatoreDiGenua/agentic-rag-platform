# La generazione dell'ontologia ha un proprio budget e un proprio modello. I test
# verificano che questi valori non cambino l'assetto della chat.

from unittest.mock import Mock, patch

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.services.collection_jobs import generate


def settings():
    return Settings.model_construct(llm_reasoning_effort="high")


def test_ontology_uses_dedicated_model_budget_and_reasoning_without_mutating_chat():
    configured = settings()
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = {
        "domain_name": "AI Act",
        "classes": [{"id": "AISystem", "label": "AI system"}],
    }
    with (
        patch("app.services.collection_jobs.get_settings", return_value=configured),
        patch(
            "app.services.collection_jobs.build_open_ai_model", return_value=model
        ) as build,
    ):
        result = generate("ontology", [])
    assert result.classes[0].id == "AISystem"
    assert build.call_args.kwargs == {
        "model": "auto/best-reasoning",
        "timeout": 180,
        "max_retries": 0,
        "max_tokens": 8192,
    }
    assert build.call_args.args[0].llm_reasoning_effort == "medium"
    assert configured.llm_reasoning_effort == "high"
    prompt = model.with_structured_output.return_value.invoke.call_args.args[0][0][1]
    assert "at most 12 classes and 20 relations" in prompt


def test_metadata_preserves_existing_configuration():
    configured = settings()
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = {
        "name": "AI Act",
        "description": "Rules",
        "keywords": ["AI"],
    }
    with (
        patch("app.services.collection_jobs.get_settings", return_value=configured),
        patch(
            "app.services.collection_jobs.build_open_ai_model", return_value=model
        ) as build,
    ):
        generate("metadata", [])
    build.assert_called_once_with(configured, timeout=60, max_retries=0)


def test_oversized_generated_ontology_is_rejected_without_truncation():
    configured = settings().model_copy(update={"ontology_max_classes": 1})
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = {
        "domain_name": "AI Act",
        "classes": [{"id": "A", "label": "A"}, {"id": "B", "label": "B"}],
    }
    with (
        patch("app.services.collection_jobs.get_settings", return_value=configured),
        patch("app.services.collection_jobs.build_open_ai_model", return_value=model),
        pytest.raises(ValueError, match="configured vocabulary limits"),
    ):
        generate("ontology", [])


@pytest.mark.parametrize(
    "field,value",
    [
        ("ONTOLOGY_TIMEOUT_SECONDS", 0),
        ("ONTOLOGY_MAX_CLASSES", 101),
        ("ONTOLOGY_MAX_RELATIONS", -1),
        ("ONTOLOGY_MAX_TOKENS", 0),
    ],
)
def test_invalid_limits_are_rejected(field, value):
    config = {
        "EMBEDDING_MODEL": "test",
        "OMNIROUTE_URL": "http://localhost/v1/chat/completions",
        "OMNIROUTE_API_KEY": "test",
        "OMNIROUTE_MODEL": "chat",
        "OPEN_AI_URL": "http://localhost/v1",
        "POSTGRES_HOST": "localhost",
        "POSTGRES_PORT": 1,
        "POSTGRES_DB": "test",
        "POSTGRES_USER": "test",
        "POSTGRES_PASSWORD": "test",
        field: value,
    }
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **config)


def test_model_builder_forwards_budget_to_same_gateway():
    from app.services.open_ai_model import build_open_ai_model

    configured = settings().model_copy(
        update={
            "open_ai_url": "http://gateway/v1",
            "omniroute_model": "chat",
            "omniroute_api_key": "test",
        }
    )
    with patch("app.services.open_ai_model.ChatOpenAI") as constructor:
        build_open_ai_model(
            configured, model="auto/best-reasoning", timeout=180, max_tokens=8192
        )
    assert constructor.call_args.kwargs["base_url"] == "http://gateway/v1"
    assert constructor.call_args.kwargs["max_tokens"] == 8192
