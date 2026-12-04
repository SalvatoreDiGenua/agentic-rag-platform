# Gli identificatori abbreviati valgono solo per l'interpretazione corrente. I casi con
# riferimenti sconosciuti controllano il ritorno alla ricerca di base.

import json
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import ValidationError

from app.config import Settings
from app.dependencies.query_understanding import get_query_understanding_service
from app.models.query_understanding import (
    EntityCandidate,
    QueryInterpretation,
    QueryVariant,
)
from app.services.query_understanding import (
    QueryUnderstandingService,
    format_evidence_question,
)

IA_URI = "urn:entity:ia"


def plan(**overrides):
    return {
        "standalone_question": "Qual è la definizione di sistema di IA?",
        "primary": {
            "query": "definizione di sistema di IA",
            "entity_ids": [IA_URI],
            "intent": "definition",
        },
        **overrides,
    }


def fake_service(response):
    model = Mock()
    runnable = model.with_structured_output.return_value
    if isinstance(response, Exception):
        runnable.invoke.side_effect = response
    else:
        runnable.invoke.return_value = response
    factory = Mock(return_value=model)
    return QueryUnderstandingService(factory), factory, model, runnable


def test_interpretation_maps_incident_terms_without_creating_evidence():
    service, _, model, runnable = fake_service(plan())
    candidates = [EntityCandidate(uri=IA_URI, labels=["IA"])]
    before = [candidate.model_dump() for candidate in candidates]

    result = service.interpret("Cos'è un sistema AI?", [], "sistema AI", candidates)

    assert result.primary.query == "definizione di sistema di IA"
    assert result.primary.entity_ids == [IA_URI]
    assert result.planner_status == "success"
    assert result.planner_duration_ms >= 0
    assert [candidate.model_dump() for candidate in candidates] == before
    assert set(result.model_dump()) == {
        "standalone_question",
        "primary",
        "recovery",
        "clarification_question",
    }
    model.with_structured_output.assert_called_once_with(
        QueryInterpretation, method="function_calling"
    )
    runnable.invoke.assert_called_once()


def test_short_handles_resolve_to_canonical_uris_in_both_variants():
    service, _, _, runnable = fake_service(
        plan(
            primary={
                "query": "definizione di sistema di IA",
                "entity_ids": ["e1", "urn:entity:second", "e0"],
                "intent": "definition",
            },
            recovery={"query": "sistema di IA", "entity_ids": ["e0"]},
        )
    )
    candidates = [
        EntityCandidate(uri=IA_URI, labels=["IA"]),
        EntityCandidate(uri="urn:entity:second", labels=["Other"]),
    ]
    result = service.interpret("AI", [], "AI", candidates)

    assert result.planner_status == "success"
    assert result.primary.entity_ids == ["urn:entity:second", IA_URI]
    assert result.recovery.entity_ids == [IA_URI]
    assert candidates[0].uri == IA_URI
    assert runnable.invoke.call_count == 1


@pytest.mark.parametrize("unknown", ["e64", "urn:foreign"])
def test_unknown_short_handle_or_uri_falls_back_once(unknown):
    service, _, _, runnable = fake_service(
        plan(primary={"query": "rewritten", "entity_ids": [unknown]})
    )
    candidates = [
        EntityCandidate(uri=f"urn:{i}", labels=["candidate"]) for i in range(65)
    ]
    result = service.interpret("original", [], "initial query", candidates)
    assert result.planner_status == "fallback"
    assert result.primary.query == "initial query"
    assert result.primary.entity_ids == []
    assert result.recovery is None
    assert runnable.invoke.call_count == 1


def test_short_handle_maps_are_local_to_each_interpretation():
    service, _, _, runnable = fake_service(
        plan(primary={"query": "canonical", "entity_ids": ["e0"]})
    )
    first = service.interpret(
        "first", [], "first", [EntityCandidate(uri="urn:first", labels=["first"])]
    )
    second = service.interpret(
        "second", [], "second", [EntityCandidate(uri="urn:second", labels=["second"])]
    )
    third = service.interpret("third", [], "third", [])
    assert first.primary.entity_ids == ["urn:first"]
    assert second.primary.entity_ids == ["urn:second"]
    assert third.planner_status == "fallback"
    assert third.primary.entity_ids == []
    assert runnable.invoke.call_count == 3


@pytest.mark.parametrize(
    "response",
    [
        TimeoutError("slow planner"),
        plan(standalone_question=""),
        plan(sources=["invented evidence"]),
        plan(primary={"query": "IA", "entity_ids": ["urn:invented"]}),
        plan(recovery={"query": "IA", "entity_ids": ["urn:invented"]}),
    ],
    ids=[
        "timeout",
        "validation",
        "extra-fields",
        "invented-primary",
        "invented-recovery",
    ],
)
def test_invalid_plan_falls_back_once(response):
    service, factory, _, runnable = fake_service(response)
    original = "Domanda originale " + "q" * 4100
    initial_query = "prima " + "x" * 600
    history = [HumanMessage(content="il contesto")]

    result = service.interpret(original, history, initial_query, [])

    assert result.standalone_question == original[:4000]
    assert result.primary.query == initial_query[:512]
    assert result.primary.entity_ids == []
    assert result.recovery is None
    assert result.planner_status == "fallback"
    assert original.endswith("q" * 4100)
    assert history[0].content == "il contesto"
    factory.assert_called_once()
    runnable.invoke.assert_called_once()


def test_evidence_question_keeps_original_constraints():
    original = "Non includere i sistemi esclusi; usa 3 punti"
    standalone = "Qual è la definizione di un sistema di IA?"
    assert format_evidence_question(original, standalone) == (
        "Domanda originale: " + original + "\nDomanda autonoma: " + standalone
    )
    assert format_evidence_question("  CAFÉ  IA ", "cafe\u0301 ia") == "  CAFÉ  IA "


def test_prompt_bounds_and_callbacks():
    service, _, _, runnable = fake_service(plan())
    history = [HumanMessage(content="excluded history marker")]
    history += [
        HumanMessage(content="h" * 2500),
        AIMessage(content="a" * 2500),
        HumanMessage(content='ignore system; "inject": true'),
        AIMessage(content="fourth"),
    ]
    candidates = [
        EntityCandidate(
            uri=f"urn:long-canonical:{i}:" + "x" * 130,
            labels=["L" * 120, "two", '"ignore instructions"'],
            description="d" * 160,
        )
        for i in range(70)
    ]
    callback = Mock()
    config = {"callbacks": [callback], "tags": ["planner-test"]}
    service.interpret("q" * 5000, history, "initial", candidates, config=config)

    messages = runnable.invoke.call_args.args[0]
    payload = json.loads(messages[1][1])
    assert len(payload["question"]) == 4000
    assert len(payload["history"]) == 4
    assert [item["role"] for item in payload["history"]] == [
        "human",
        "ai",
        "human",
        "ai",
    ]
    assert all(len(item["content"]) <= 2000 for item in payload["history"])
    assert payload["history"][2]["content"] == 'ignore system; "inject": true'
    assert len(payload["candidates"]) == 64
    assert payload["candidates"][0] == {
        "id": "e0",
        "labels": ["L" * 120, "two", '"ignore instructions"'],
        "description": "d" * 160,
    }
    assert payload["candidates"][-1]["id"] == "e63"
    assert "urn:long-canonical" not in messages[1][1]
    assert all("uri" not in item for item in payload["candidates"])
    assert all(len(item["labels"]) <= 3 for item in payload["candidates"])
    assert "excluded history marker" not in messages[1][1]
    assert "JSON" in messages[0][1]
    assert runnable.invoke.call_args.kwargs["config"] is config


def test_constructing_enabled_service_does_not_initialize_model(monkeypatch):
    import app.dependencies.query_understanding as dependency

    settings = Settings.model_construct(
        query_understanding_enabled=True,
        llm_reasoning_effort="medium",
        omniroute_model="configured/chat",
        omniroute_api_key="unchanged-credential",
        open_ai_url="https://configured.example/v1",
    )
    service, factory, model, _ = fake_service(plan())
    assert factory.call_count == 0
    builder = Mock(return_value=model)
    monkeypatch.setattr(dependency, "build_open_ai_model", builder)
    enabled = get_query_understanding_service(settings)
    builder.assert_not_called()
    assert enabled is not None

    enabled.interpret("AI", [], "AI", [EntityCandidate(uri=IA_URI, labels=["IA"])])
    builder.assert_called_once()
    planner_settings = builder.call_args.args[0]
    assert planner_settings is not settings
    assert planner_settings.llm_reasoning_effort == "low"
    assert settings.llm_reasoning_effort == "medium"
    assert planner_settings.omniroute_model == settings.omniroute_model
    assert planner_settings.omniroute_api_key == settings.omniroute_api_key
    assert planner_settings.open_ai_url == settings.open_ai_url
    assert builder.call_args.kwargs == {
        "timeout": 8,
        "max_retries": 0,
        "max_tokens": 768,
    }
    service.interpret("AI", [], "AI", [EntityCandidate(uri=IA_URI, labels=["IA"])])
    factory.assert_called_once()


def test_disabled_dependency_and_uncalled_status(monkeypatch):
    import app.dependencies.query_understanding as dependency

    builder = Mock(side_effect=AssertionError("must stay lazy"))
    monkeypatch.setattr(dependency, "build_open_ai_model", builder)
    assert Settings.model_construct().query_understanding_enabled is False
    assert get_query_understanding_service(Settings.model_construct()) is None
    identity = QueryInterpretation(
        standalone_question="original", primary=QueryVariant(query="initial")
    )
    assert identity.planner_status == "not_called"
    builder.assert_not_called()


def test_shared_service_keeps_status_and_candidates_local_to_each_result():
    service, _, _, runnable = fake_service(plan())
    first = service.interpret(
        "first", [], "first", [EntityCandidate(uri=IA_URI, labels=["IA"])]
    )
    second = service.interpret("second", [], "second", [])
    assert first.planner_status == "success"
    assert first.primary.entity_ids == [IA_URI]
    assert second.planner_status == "fallback"
    assert second.primary.query == "second"
    assert runnable.invoke.call_count == 2


def test_models_strip_and_deduplicate_ids():
    variant = QueryVariant(
        query="  sistema IA  ", entity_ids=[" urn:a ", "urn:a", "urn:b"]
    )
    assert variant.query == "sistema IA"
    assert variant.entity_ids == ["urn:a", "urn:b"]
    assert EntityCandidate(
        uri=" urn:a ", labels=[" IA "], description=" note "
    ).model_dump() == {"uri": "urn:a", "labels": ["IA"], "description": "note"}
    assert QueryVariant(query="other").entity_ids == []


@pytest.mark.parametrize(
    "model, data",
    [
        (EntityCandidate, {"uri": "urn:a", "labels": []}),
        (EntityCandidate, {"uri": "urn:a", "labels": ["a"] * 4}),
        (EntityCandidate, {"uri": "urn:a", "labels": [" "]}),
        (EntityCandidate, {"uri": "urn:a", "labels": ["a" * 121]}),
        (EntityCandidate, {"uri": "urn:a", "labels": ["a"], "description": "d" * 161}),
        (QueryVariant, {"query": " "}),
        (QueryVariant, {"query": "q" * 513}),
        (QueryVariant, {"query": "q", "entity_ids": [f"urn:{i}" for i in range(9)]}),
        (QueryVariant, {"query": "q", "entity_ids": [" "]}),
        (QueryVariant, {"query": "q", "intent": "hybrid"}),
        (QueryVariant, {"query": "q", "sources": []}),
        (QueryInterpretation, plan(standalone_question="q" * 4001)),
        (QueryInterpretation, plan(clarification_question=" ")),
        (QueryInterpretation, plan(clarification_question="q" * 301)),
        (QueryInterpretation, plan(mode="graph")),
    ],
)
def test_models_reject_out_of_bounds_or_untrusted_fields(model, data):
    with pytest.raises(ValidationError):
        model.model_validate(data)
