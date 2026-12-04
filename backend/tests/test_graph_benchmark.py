# Le fixture sintetiche rendono verificabili i calcoli sulle citazioni e la
# compatibilità dei dataset senza eseguire un confronto tramite l'API.

import csv
import hashlib
import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from pypdf import PdfReader

from app.models.ontology import OntologySchema
from app.services.pdf_extractor import _extract_page_text
from benchmarks import graph_rag
from benchmarks.graph_rag import (
    Dataset,
    Question,
    Reference,
    retrieval_metrics,
    run,
    synthetic_pdf,
)


def test_synthetic_pdf_preserves_pages_and_escaped_text():
    pages = [
        "The Brake (B) is required.",
        "La verifica è necessaria. The path is A\\B.",
    ]
    pdf = PdfReader(BytesIO(synthetic_pdf(pages)))
    assert [page.extract_text().strip() for page in pdf.pages] == pages


def test_metrics_count_each_reference_once_and_handle_empty_gold():
    first = Reference(document="one.pdf", page=1, quote="brake")
    second = Reference(document="two.pdf", page=2, quote="pad")
    wrong = Reference(document="two.pdf", page=1, quote="pad")
    assert retrieval_metrics([[first], [first], [wrong]], [first, second], 3) == (
        2 / 3,
        1 / 2,
    )
    assert retrieval_metrics([], [], 3) == (0, None)


def test_reciprocal_rank_uses_first_matching_chunk_and_handles_empty_gold():
    gold = Reference(document="manual.pdf", page=2, quote="Ceramic Coating")
    wrong_page = Reference(document="manual.pdf", page=1, quote="Ceramic Coating")
    wrong_quote = Reference(document="manual.pdf", page=2, quote="Brake Pad")
    hits = [[wrong_page], [wrong_quote], [wrong_quote, gold], [gold]]

    assert graph_rag.reciprocal_rank(hits, [gold]) == 1 / 3
    assert graph_rag.reciprocal_rank(hits[:2], [gold]) == 0.0
    assert graph_rag.reciprocal_rank(hits, []) is None


def _definition_question():
    return Question(
        id="definition-it-acronym",
        category="factual",
        query="Che cosa si intende per sistema AI?",
        reference_answer="Un sistema automatizzato che inferisce come generare output.",
        required_phrases=["sistema automatizzato", "inferisce"],
        evidence=[
            Reference(
                document="definition.pdf",
                page=4,
                quote="Un sistema automatizzato che inferisce come generare output.",
            )
        ],
    )


def test_historical_question_defaults_allow_legacy_datasets():
    question = _definition_question()

    assert question.family_id is None
    assert question.split == "dev"
    assert question.expected_abstention is False
    assert question.prior_user_turns == []


@pytest.mark.parametrize("group", ["family", "source document"])
def test_dataset_rejects_split_leakage_across_families_or_documents(group):
    first = _definition_question().model_copy(update={"family_id": "same"})
    second = first.model_copy(update={"id": "test-variant", "split": "test"})
    if group == "family":
        second.evidence = [Reference(document="other.pdf", page=1)]
    else:
        second.family_id = "other"

    with pytest.raises(ValueError, match=group):
        Dataset(corpus="real", questions=[first, second])


def test_committed_fixtures_cover_held_out_sources_and_query_variants():
    directory = Path(__file__).parents[1] / "benchmarks"
    synthetic = Dataset.model_validate_json((directory / "synthetic.json").read_bytes())
    real = Dataset.model_validate_json(
        (directory / "query_understanding.json").read_bytes()
    )

    assert {q.split for q in synthetic.questions} == {"dev", "test"}
    assert all(q.family_id for q in [*synthetic.questions, *real.questions])
    assert {q.category for q in synthetic.questions} >= {
        "rare_term",
        "synonym",
        "acronym",
        "definition",
        "multi_hop",
        "follow_up",
    }
    assert any(q.expected_abstention for q in synthetic.questions)
    assert any(q.prior_user_turns for q in real.questions)
    for question in synthetic.questions:
        for reference in question.evidence:
            assert (
                reference.quote
                in synthetic.documents[reference.document][reference.page - 1]
            )


def test_real_corpus_evidence_matches_the_text_ingestion_extracts():
    backend = Path(__file__).parents[1]
    dataset = Dataset.model_validate_json(
        (backend / "benchmarks" / "query_understanding.json").read_bytes()
    )
    pages = {}
    for question in dataset.questions:
        for reference in question.evidence:
            key = reference.document, reference.page
            if key not in pages:
                document = PdfReader(backend / "data" / "ai_act" / reference.document)
                pages[key] = graph_rag._normalized(
                    _extract_page_text(document.pages[reference.page - 1])
                )
            assert graph_rag._normalized(reference.quote) in pages[key]


def test_synthetic_qualification_set_has_ten_independent_held_out_cases_per_group():
    fixtures = Path(__file__).parents[1] / "benchmarks"
    qualification = Dataset.model_validate_json(
        (fixtures / "synthetic_qualification.json").read_bytes()
    )
    smoke = Dataset.model_validate_json((fixtures / "synthetic.json").read_bytes())
    assert qualification.documents.keys().isdisjoint(smoke.documents)

    groups = {
        name: []
        for name in (
            "identifiers",
            "synonym",
            "multi_hop",
            "insufficient_evidence",
            "follow_up",
        )
    }
    for question in qualification.questions:
        assert question.split == "test"
        groups[question.primary_group].append(question)

    for group, questions in groups.items():
        assert len(questions) >= 10, group
        assert all(
            question.family_id and question.annotated_documents
            for question in questions
        )
        assert len({question.family_id for question in questions}) == len(questions), (
            group
        )
        seen_documents = set()
        for question in questions:
            assert seen_documents.isdisjoint(question.annotated_documents), question.id
            seen_documents.update(question.annotated_documents)
            if group == "insufficient_evidence":
                assert question.expected_abstention and not question.evidence
            else:
                assert question.evidence
            if group == "multi_hop":
                assert len({reference.document for reference in question.evidence}) >= 2
                assert len(question.graph_path) >= 5
            if group == "follow_up":
                assert question.prior_user_turns


def test_synthetic_qualification_references_match_extracted_physical_pages():
    path = Path(__file__).parents[1] / "benchmarks" / "synthetic_qualification.json"
    dataset = Dataset.model_validate_json(path.read_bytes())
    pages = {
        name: PdfReader(BytesIO(synthetic_pdf(text))).pages
        for name, text in dataset.documents.items()
    }
    for question in dataset.questions:
        assert question.annotated_documents <= pages.keys()
        assert all(
            graph_rag._normalized(phrase)
            in graph_rag._normalized(question.reference_answer)
            for phrase in question.required_phrases
        ), question.id
        for reference in question.evidence:
            assert reference.quote, question.id
            page = pages[reference.document][reference.page - 1]
            assert graph_rag._normalized(reference.quote) in graph_rag._normalized(
                _extract_page_text(page)
            ), question.id


@pytest.mark.parametrize("page, recall, complete", [(2, 0.0, False), (4, 1.0, True)])
def test_agent_definition_metrics_reject_intro_only_citation(page, recall, complete):
    question = _definition_question()

    def dispatch(request):
        if request.url.path == "/conversations":
            return httpx.Response(200, json={"id": "definition"})
        if request.method == "DELETE":
            return httpx.Response(200)
        events = [
            {"type": "content", "delta": question.reference_answer},
            {
                "type": "citations",
                "references": [
                    {
                        "filename": "definition.pdf",
                        "page_number": page,
                        "text_quote": question.evidence[0].quote,
                    }
                ],
            },
            {"type": "done"},
        ]
        return httpx.Response(200, content="\n".join(map(json.dumps, events)))

    with httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    ) as client:
        answer = graph_rag._answer(client, question, (None, None))
    assert answer["answer_citation_recall"] == recall
    assert answer["answer_evidence_complete"] is complete


def test_answer_reference_metrics_count_unique_expected_and_unknown_no_gold():
    first = Reference(document="definition.pdf", page=4, quote="full definition")
    second = Reference(document="definition.pdf", page=5, quote="explanation")
    assert graph_rag.answer_reference_metrics([first, first], [first, second]) == (
        0.5,
        False,
    )
    assert graph_rag.answer_reference_metrics([], [first]) == (0.0, False)
    intro_on_gold_page = Reference(document="definition.pdf", page=4, quote="intro")
    assert graph_rag.answer_reference_metrics([intro_on_gold_page], [first]) == (
        0.0,
        False,
    )
    assert graph_rag.answer_reference_metrics([first], []) == (None, None)


@pytest.mark.parametrize("with_usage", [False, True])
def test_agent_query_evaluation_does_not_claim_raw_endpoint_recall_improved(with_usage):
    question = _definition_question()
    dataset = Dataset(corpus="real", questions=[question])
    collection_id = uuid4()
    mode = "vector"

    def dispatch(request):
        nonlocal mode
        route = request.url.path
        if route == f"/collections/{collection_id}":
            return httpx.Response(200, json={"active_ontology_id": None})
        if route == "/agent-settings":
            if request.method == "PUT":
                payload = json.loads(request.content)
                assert set(payload) == {"retrieval_mode"}
                mode = payload["retrieval_mode"]
            return httpx.Response(200, json={"retrieval_mode": mode})
        if route == "/retrieval":
            return httpx.Response(
                200,
                json={
                    "chunks": [],
                    "retrieval_mode": mode,
                    "effective_mode": mode,
                    "graph_status": "ready",
                    "processing_time_ms": 1,
                },
            )
        if route == "/conversations":
            return httpx.Response(200, json={"id": "rewritten"})
        if request.method == "DELETE":
            return httpx.Response(200)
        steps = [
            {"call_id": "search-1", "status": "running", "result": None},
            {
                "call_id": "search-1",
                "status": "success",
                "result": "Retrieval: graph → graph\nQuery: sistema IA",
            },
            {
                "call_id": "search-1",
                "status": "success",
                "result": "Retrieval: graph → graph\nQuery: sistema IA",
            },
            {"call_id": "search-2", "status": "error", "result": "timeout"},
            {"call_id": "search-3", "status": "running", "result": None},
        ]
        events = [
            {
                "type": "tool_activity",
                "step": {
                    "name": "search_knowledge_base",
                    "arguments": '{"query":"sistema IA"}',
                    **step,
                },
            }
            for step in steps
        ]
        events += [
            {"type": "content", "delta": question.reference_answer},
            {
                "type": "citations",
                "references": [
                    {
                        "filename": "definition.pdf",
                        "page_number": 4,
                        "text_quote": question.evidence[0].quote,
                    }
                ],
            },
            {
                "type": "done",
                "agent_type": "langgraph",
                **(
                    {
                        "token_usage": {
                            "same-chat-and-planner-model": {
                                "input_tokens": 120,
                                "output_tokens": 30,
                            }
                        }
                    }
                    if with_usage
                    else {}
                ),
            },
        ]
        return httpx.Response(200, content="\n".join(map(json.dumps, events)))

    with httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    ) as client:
        (row,) = run(
            client,
            dataset,
            2,
            True,
            collection_id=collection_id,
            regimes=["graph-generic"],
        )
    assert row["recall_at_k"] == 0.0
    assert row["reciprocal_rank"] == 0.0
    assert row["requested_mode"] == "graph"
    assert row["evidence_complete"] is False
    assert row["retrieval_metric_scope"] == "raw_retrieval"
    assert row["answer_citation_recall"] == 1.0
    assert row["answer_evidence_complete"] is True
    assert row["answer_search_tool_count"] == 2
    assert row["answer_effective_modes"] == ["graph"]
    assert len(row["answer_retrieval_traces"]) == 2
    assert row["answer_agent_type"] == "langgraph"
    assert row["answer_input_tokens"] == (120 if with_usage else None)
    assert row["answer_output_tokens"] == (30 if with_usage else None)
    assert row["answer_token_scope"] == "total_including_planner"
    assert row["planner_input_tokens"] is None
    assert row["planner_output_tokens"] is None
    assert mode == "vector"


def test_benchmark_uses_same_query_in_each_mode_and_keeps_effective_mode():
    source = Path(__file__).parents[1] / "benchmarks" / "synthetic.json"
    dataset = Dataset.model_validate_json(source.read_bytes())
    mode = "graph"

    def dispatch(request):
        nonlocal mode
        if request.url.path == "/agent-settings":
            if request.method == "PUT":
                mode = json.loads(request.content)["retrieval_mode"]
            return httpx.Response(200, json={"retrieval_mode": mode})

        payload = json.loads(request.content)
        assert payload["query"] == dataset.questions[0].query
        assert payload["top_k"] == 2 and payload["rerank"]
        assert "retrieval_mode" not in payload
        return httpx.Response(
            200,
            json={
                "chunks": [],
                "retrieval_mode": mode,
                "effective_mode": "vector" if mode == "hybrid" else mode,
                "graph_status": "not_indexed" if mode != "vector" else None,
                "processing_time_ms": 2,
            },
        )

    with httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    ) as client:
        rows = list(
            run(
                client,
                dataset.model_copy(update={"questions": dataset.questions[:1]}),
                2,
                False,
            )
        )
    assert [row["mode"] for row in rows] == ["vector", "graph", "hybrid"]
    assert [row["effective_mode"] for row in rows] == ["vector", "graph", "vector"]
    assert mode == "graph"


def test_benchmark_exports_json_csv_and_index_cost(tmp_path, monkeypatch):
    source = Path(__file__).parents[1] / "benchmarks" / "synthetic.json"
    dataset = Dataset.model_validate_json(source.read_bytes())
    dataset.questions = dataset.questions[:1]
    path = tmp_path / "dataset.json"
    path.write_text(dataset.model_dump_json(), encoding="utf-8")
    mode = "vector"

    def dispatch(request):
        nonlocal mode
        route = request.url.path
        if route == "/documents":
            data = [
                {"id": str(index), "name": name}
                for index, name in enumerate(dataset.documents)
            ]
        elif route.startswith("/knowledge-graph/documents/"):
            data = {"status": "ready", "input_tokens": 1_000, "output_tokens": 500}
        elif route == "/knowledge-graph/stats":
            data = {"available": True}
        elif route == "/agent-settings":
            if request.method == "PUT":
                mode = json.loads(request.content)["retrieval_mode"]
            data = {"active_agent": "langgraph", "retrieval_mode": mode}
        else:
            data = {
                "chunks": [],
                "retrieval_mode": mode,
                "effective_mode": mode,
                "graph_status": None,
                "processing_time_ms": 2,
            }
        return httpx.Response(200, json=data)

    client = httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    )
    monkeypatch.setattr(graph_rag.httpx, "Client", lambda **_: client)
    monkeypatch.delenv("GRAPH_BENCH_PASSWORD", raising=False)
    monkeypatch.setattr(
        "sys.argv",
        [
            "graph_rag",
            "--dataset",
            str(path),
            "--output",
            str(tmp_path / "results"),
            "--label",
            "simulation",
            "--commit",
            "1234567890123456789012345678901234567890",
            "--model",
            "chat=test-chat-v1",
            "--index-input-rate",
            "2",
            "--index-output-rate",
            "4",
        ],
    )
    graph_rag.main()

    output = tmp_path / "results"
    report = json.loads((output / "results.json").read_text(encoding="utf-8"))
    assert report["configuration"]["corpus"] == "synthetic"
    assert (
        report["configuration"]["dataset_sha256"]
        == hashlib.sha256(path.read_bytes()).hexdigest()
    )
    assert (
        report["configuration"]["commit"] == "1234567890123456789012345678901234567890"
    )
    assert report["configuration"]["models"] == {"chat": "test-chat-v1"}
    assert report["configuration"]["local_seeds"] == {}
    assert report["configuration"]["top_k"] == 10
    assert mode == "vector"
    assert len(report["results"]) == 3
    assert all(row["estimated_cost"] == 0.004 for row in report["indexing"])
    for filename, count in [
        ("retrieval.csv", 3),
        ("indexing.csv", len(dataset.documents)),
    ]:
        with (output / filename).open(encoding="utf-8", newline="") as csv_file:
            assert len(list(csv.DictReader(csv_file))) == count


def test_aggregation_compares_only_intersection_and_distinguishes_zero_from_missing():
    rows = [
        {
            "regime": "vector",
            "question_id": "same",
            "split": "test",
            "category": "factual",
            "reciprocal_rank": 0.0,
        },
        {
            "regime": "graph",
            "question_id": "same",
            "split": "test",
            "category": "factual",
            "reciprocal_rank": None,
        },
        {
            "regime": "graph",
            "question_id": "unpaired",
            "split": "test",
            "category": "factual",
            "reciprocal_rank": 1.0,
        },
    ]

    summary = graph_rag.summarize(rows)

    assert summary["paired_question_ids"] == ["same"]
    vector = summary["by_regime"]["vector"]
    graph = summary["by_regime"]["graph"]
    assert vector["overall"]["mrr"] == {"mean": 0.0, "observed": 1}
    assert graph["overall"]["mrr"] == {"mean": None, "observed": 0}
    assert graph["by_split"]["test"]["case_count"] == 1


def test_summary_aggregates_rare_terms_and_acronyms_in_the_identifiers_group():
    rows = [
        {
            "regime": "vector",
            "question_id": "code",
            "primary_group": "identifiers",
            "category": "rare_term",
            "reciprocal_rank": 0.0,
        },
        {
            "regime": "vector",
            "question_id": "sigla",
            "primary_group": "identifiers",
            "category": "acronym",
            "reciprocal_rank": 1.0,
        },
    ]
    result = graph_rag.summarize(rows)["by_regime"]["vector"]["by_primary_group"][
        "identifiers"
    ]

    assert result["case_count"] == 2
    assert result["mrr"] == {"mean": 0.5, "observed": 2}


@pytest.mark.parametrize("regime", tuple(graph_rag.REGIMES))
def test_five_regimes_keep_one_collection_and_validate_active_ontology(regime):
    collection_id = uuid4()
    active_id = str(uuid4()) if regime.endswith("domain") else None
    dataset = Dataset.model_validate_json(
        (Path(__file__).parents[1] / "benchmarks" / "synthetic.json").read_bytes()
    )
    dataset.questions = dataset.questions[:1]
    mode = "vector"
    retrieved = []

    def dispatch(request):
        nonlocal mode
        route = request.url.path
        if route == f"/collections/{collection_id}":
            return httpx.Response(200, json={"active_ontology_id": active_id})
        if route == "/agent-settings":
            if request.method == "PUT":
                mode = json.loads(request.content)["retrieval_mode"]
            return httpx.Response(200, json={"retrieval_mode": mode})
        assert route == "/retrieval"
        assert request.url.params["collection_id"] == str(collection_id)
        retrieved.append(mode)
        return httpx.Response(
            200,
            json={
                "chunks": [],
                "retrieval_mode": mode,
                "effective_mode": mode,
                "graph_status": None,
                "processing_time_ms": 1,
            },
        )

    with httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    ) as client:
        (row,) = run(
            client,
            dataset,
            2,
            False,
            collection_id=collection_id,
            expected_ontology_id=active_id,
            regimes=[regime],
        )
    assert row["regime"] == regime
    assert row["collection_id"] == str(collection_id)
    assert row["active_ontology_id"] == active_id
    assert retrieved == [graph_rag.REGIMES[regime][0]]
    assert mode == "vector"


def test_domain_regime_refuses_unexpected_active_version_before_retrieval():
    collection_id = uuid4()
    requests = []

    def dispatch(request):
        requests.append(request.url.path)
        return httpx.Response(200, json={"active_ontology_id": str(uuid4())})

    dataset = Dataset.model_validate_json(
        (Path(__file__).parents[1] / "benchmarks" / "synthetic.json").read_bytes()
    )
    with (
        httpx.Client(
            transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
        ) as client,
        pytest.raises(RuntimeError, match="expected-ontology-id"),
    ):
        list(
            run(
                client,
                dataset,
                2,
                False,
                collection_id=collection_id,
                expected_ontology_id=uuid4(),
                regimes=["graph-domain"],
            )
        )
    assert requests == [f"/collections/{collection_id}"]


@pytest.mark.parametrize("no_gold", [False, True])
def test_answer_conversation_creation_stream_and_cleanup_keep_collection_scope(no_gold):
    collection_id = uuid4()
    dataset = Dataset.model_validate_json(
        (Path(__file__).parents[1] / "benchmarks" / "synthetic.json").read_bytes()
    )
    calls = []
    question = dataset.questions[0].model_copy(
        update={"evidence": []} if no_gold else {}
    )

    def dispatch(request):
        assert request.url.params["collection_id"] == str(collection_id)
        calls.append((request.method, request.url.path))
        if request.url.path == "/conversations":
            return httpx.Response(200, json={"id": "chat"})
        if request.method == "DELETE":
            return httpx.Response(200)
        assert json.loads(request.content)["query"] == dataset.questions[0].query
        return httpx.Response(
            200,
            content='{"type":"content","delta":"Ceramic Coating"}\n{"type":"done"}\n',
        )

    with httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    ) as client:
        answer = graph_rag._answer(
            client, question, (None, None), collection_id=collection_id
        )
    assert answer["answer"] == "Ceramic Coating"
    assert answer["answer_citation_recall"] == (None if no_gold else 0.0)
    assert answer["answer_evidence_complete"] is (None if no_gold else False)
    assert answer["citation_accuracy"] is None
    assert calls == [
        ("POST", "/conversations"),
        ("POST", "/conversations/chat/messages/stream"),
        ("DELETE", "/conversations/chat"),
    ]


@pytest.mark.parametrize(
    "status, correct",
    [("insufficient_evidence", True), ("verified", False), (None, None)],
)
def test_structured_abstention_ignores_response_wording(status, correct):
    question = _definition_question().model_copy(
        update={"expected_abstention": True, "evidence": []}
    )

    def dispatch(request):
        if request.url.path == "/conversations":
            return httpx.Response(200, json={"id": "chat"})
        if request.method == "DELETE":
            return httpx.Response(204)
        events = [
            {"type": "content", "delta": "Nessun dato disponibile"},
            {"type": "done", "verification_status": status},
        ]
        return httpx.Response(200, content="\n".join(map(json.dumps, events)))

    with httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    ) as client:
        result = graph_rag._answer(client, question, (None, None))

    assert result["answer_abstention_correct"] is correct
    assert result["answer_phrase_match"] is None
    assert result["answer_citation_recall"] is None


@pytest.mark.parametrize(
    "status, has_tools",
    [("verified", True), ("partial_verified", True), ("insufficient_evidence", False)],
)
def test_benchmark_separates_first_tool_event_from_verified_content(
    status, has_tools, monkeypatch
):
    ticks = iter([0.0, 1.0, *([1.1] if has_tools else []), 1.2, 1.3, 1.4])
    monkeypatch.setattr(graph_rag, "perf_counter", lambda: next(ticks))

    def dispatch(request):
        if request.url.path == "/conversations":
            return httpx.Response(200, json={"id": "chat"})
        if request.method == "DELETE":
            return httpx.Response(204)
        events = []
        if has_tools:
            events.append(
                {
                    "type": "tool_activity",
                    "step": {
                        "name": "read_page",
                        "status": "running",
                        "call_id": "read",
                    },
                }
            )
        events += [
            {"type": "content", "delta": "Risposta"},
            {
                "type": "done",
                "verification_status": status,
                "user_message_id": "user-1",
            },
        ]
        return httpx.Response(200, content="\n".join(map(json.dumps, events)))

    with httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    ) as client:
        result = graph_rag._answer(client, _definition_question(), (None, None))
    assert result["answer_first_tool_ms"] == (pytest.approx(100) if has_tools else None)
    assert result["answer_first_content_ms"] == pytest.approx(200)
    assert result["answer_verified_content_ms"] == (
        pytest.approx(200) if has_tools else None
    )
    assert result["answer_fallback_content_ms"] == (
        None if has_tools else pytest.approx(200)
    )
    assert result["answer_done_ms"] == pytest.approx(300)
    assert result["user_message_id"] == "user-1"


@pytest.mark.parametrize(
    "event, outcome, error",
    [("error", "failed", "stream_error"), ("content", "interrupted", "missing_done")],
)
def test_benchmark_keeps_failed_case_before_next_success(event, outcome, error):
    question = _definition_question()
    dataset = Dataset(
        corpus="real",
        questions=[
            question,
            question.model_copy(update={"id": "next", "query": "Next question"}),
        ],
    )

    def dispatch(request):
        if request.url.path == "/agent-settings":
            return httpx.Response(200, json={"retrieval_mode": "vector"})
        if request.url.path == "/retrieval":
            return httpx.Response(
                200,
                json={
                    "retrieval_mode": "vector",
                    "effective_mode": "vector",
                    "graph_status": "not_requested",
                    "chunks": [],
                    "processing_time_ms": 1,
                },
            )
        if request.url.path == "/conversations":
            return httpx.Response(200, json={"id": "chat"})
        if request.method == "DELETE":
            return httpx.Response(204)
        if json.loads(request.content)["query"] == question.query:
            return httpx.Response(
                200,
                content=json.dumps(
                    {"type": event, "delta": "private", "message": "private"}
                ),
            )
        return httpx.Response(
            200, content='{"type":"done","verification_status":"not_required"}\n'
        )

    with httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    ) as client:
        results = list(
            graph_rag.run(
                client, dataset, 10, True, regimes=["vector"], continue_on_error=True
            )
        )
    assert [(row["question_id"], row["answer_outcome"]) for row in results] == [
        (question.id, outcome),
        ("next", "completed"),
    ]
    assert results[0]["answer_error"] == error
    assert results[0]["conversation_id"] == "chat"
    assert "private" not in str(results[0])


@pytest.mark.parametrize("foreign", [False, True])
def test_native_answer_seeds_same_history_for_both_runtimes_and_scores_all_anchors(
    foreign,
):
    from datetime import UTC, datetime

    from app.models.agent_settings import AgentType
    from app.models.conversation import Conversation
    from benchmarks.rag_quality import GoldQuestion

    collection_id, document_id = uuid4(), uuid4()
    native = GoldQuestion.model_validate(
        {
            "id": "native",
            "query": "What does this cover?",
            "split": "test",
            "language": "en",
            "category": "lookup",
            "document_families": ["family"],
            "answerable": True,
            "reference_answer": "Brake",
            "required_phrases": ["Brake"],
            "evidence": [
                [
                    {
                        "document_sha256": "b" * 64,
                        "page_number": 2,
                        "quote": "First passage",
                    },
                    {
                        "document_sha256": "a" * 64,
                        "page_number": 4,
                        "quote": "Alternate passage",
                    },
                ],
                [
                    {
                        "document_sha256": "a" * 64,
                        "page_number": 7,
                        "quote": "Second passage",
                    }
                ],
            ],
            "prior_turns": [{"user": "First question", "assistant": "Fixed answer"}],
        }
    )
    question = _definition_question().model_copy(
        update={
            "id": native.id,
            "query": native.query,
            "prior_user_turns": ["Prior model call"],
        }
    )
    if foreign:
        native = native.model_copy(
            update={
                "answerable": False,
                "category": "abstention",
                "evidence": (),
                "required_phrases": (),
                "reference_answer": "",
            }
        )
        question = question.model_copy(
            update={"expected_abstention": True, "evidence": []}
        )
    transcripts = {}

    class Repository:
        def get(self, identifier):
            return Conversation(
                id=identifier,
                collection_id=collection_id,
                created_at=datetime.now(UTC),
                messages=transcripts[identifier],
            )

        def add_message(self, identifier, message):
            transcripts[identifier].append(message)

    for runtime in AgentType:

        def dispatch(request, selected=runtime):
            if request.url.path == "/conversations":
                identifier = uuid4()
                transcripts[identifier] = []
                return httpx.Response(200, json={"id": str(identifier)})
            if request.method == "DELETE":
                return httpx.Response(204)
            assert json.loads(request.content)["query"] == native.query
            events = [
                {"type": "content", "delta": "Brake"},
                {
                    "type": "citations",
                    "references": [
                        {
                            "filename": "different-name.pdf",
                            "page_number": page,
                            "text_quote": quote,
                            "document_id": str(document_id),
                        }
                        for page, quote in [
                            (4, "Alternate passage"),
                            (7, "Second passage"),
                        ]
                    ],
                },
                {
                    "type": "done",
                    "agent_type": selected.value,
                    "verification_status": "insufficient_evidence"
                    if foreign
                    else "verified",
                },
            ]
            return httpx.Response(200, content="\n".join(map(json.dumps, events)))

        with httpx.Client(
            transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
        ) as client:
            answer = graph_rag._answer(
                client,
                question,
                (None, None),
                collection_id=collection_id,
                runtime=runtime,
                gold=native,
                document_hashes={uuid4() if foreign else document_id: "a" * 64},
                seed_history=lambda identifier, turns: graph_rag._seed_fixed_history(
                    Repository(), identifier, collection_id, turns
                ),
                continue_on_error=foreign,
            )
        if foreign:
            assert answer["answer_outcome"] == "failed"
            assert answer["answer_error"] == "unscoped_citation_identity"
            assert answer["answer_abstention_correct"] is None
            assert answer["answer_citations"] == []
        else:
            assert answer["answer_evidence_complete"] is True
            assert answer["answer_citation_recall"] == answer["citation_accuracy"] == 1
    sequences = [
        [(message.role, message.content) for message in history]
        for history in transcripts.values()
    ]
    assert (
        sequences == [[("user", "First question"), ("assistant", "Fixed answer")]] * 2
    )
    assert all(
        history[0].created_at < history[1].created_at
        for history in transcripts.values()
    )


def test_offline_phase_join_uses_turn_identity_and_keeps_unmatched_cases(
    tmp_path, monkeypatch
):
    cases = [
        {
            "answer_outcome": "completed",
            "user_message_id": "user-1",
            "conversation_id": "chat-1",
        },
        {"answer_outcome": "failed", "conversation_id": "chat-2"},
        {"answer_outcome": "interrupted", "conversation_id": "chat-3"},
    ]
    report = {
        "configuration": {"profile": "reuse", "repetition": 2},
        "results": [
            {
                "question_id": f"q{idx}",
                "regime": "vector",
                "answer_evaluations": [
                    {
                        "answer_requested_agent_type": "langchain",
                        "answer_transport": "stream",
                        **case,
                    }
                ],
            }
            for idx, case in enumerate(cases, 1)
        ],
    }
    records = [
        {"user_message_id": "prior", "conversation_id": "chat-1", "turn_ms": 99},
        {"user_message_id": "user-1", "conversation_id": "chat-1", "turn_ms": 10},
        {"conversation_id": "chat-2", "turn_ms": 5},
    ]
    (tmp_path / "results.json").write_text(json.dumps(report), encoding="utf-8")
    log_path = tmp_path / "backend.log"
    log_path.write_text(
        "\n".join(
            [
                "unrelated log",
                "timestamp | INFO - another message containing conversation_phase_metrics junk",
                *(
                    f"timestamp | INFO - conversation_phase_metrics {json.dumps(record)}"
                    for record in records
                ),
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        ["graph_rag", "--output", str(tmp_path), "--phase-metrics-log", str(log_path)],
    )
    graph_rag.main()
    result = json.loads((tmp_path / "phase-metrics.json").read_text(encoding="utf-8"))
    assert [row["phase_metrics"] for row in result["results"]] == [
        records[1],
        records[2],
        None,
    ]
    assert result["repetition"] == 2
    summary = result["summary"]["vector/langchain/stream"]
    assert summary["matched"] == 2
    assert summary["missing"] == 1
    assert summary["turn_ms"] == {"mean": 7.5, "observed": 2, "p95": 10}
    assert summary["outcome_rates"] == dict.fromkeys(
        ("completed", "failed", "interrupted"), 1 / 3
    )


def test_runtime_transport_matrix_replays_history_and_restores_settings():
    question = _definition_question().model_copy(
        update={"prior_user_turns": ["Read the manual", "Focus on section two"]}
    )
    dataset = Dataset(corpus="real", questions=[question])
    settings = {"active_agent": "langchain", "retrieval_mode": "hybrid"}
    conversations = {}
    cleanup = set()
    span = {"page_number": 4, "text": question.evidence[0].quote}
    citation = {
        "filename": "definition.pdf",
        "page_number": 4,
        "text_quote": span["text"],
    }

    def dispatch(request):
        route = request.url.path
        if route == "/agent-settings":
            if request.method == "PUT":
                settings.update(json.loads(request.content))
            return httpx.Response(200, json=settings)
        if route == "/retrieval":
            return httpx.Response(
                200,
                json={
                    "chunks": [],
                    "retrieval_mode": settings["retrieval_mode"],
                    "effective_mode": "vector",
                    "graph_status": None,
                    "processing_time_ms": 1,
                },
            )
        if route == "/conversations":
            conversation_id = str(len(conversations))
            conversations[conversation_id] = (settings["active_agent"], [])
            return httpx.Response(201, json={"id": conversation_id})
        conversation_id = route.split("/")[2]
        if request.method == "DELETE":
            cleanup.add(conversation_id)
            return httpx.Response(200, json=True)
        runtime, turns = conversations[conversation_id]
        assert runtime == settings["active_agent"]
        streaming = route.endswith("/stream")
        query = (
            json.loads(request.content)
            if streaming
            else dict(request.url.copy_with(query=request.content).params)
        )["query"]
        turns.append(("stream" if streaming else "sync", query))
        answer = (
            question.reference_answer if query == question.query else "Prior answer"
        )
        if streaming:
            events = [
                {"type": "content", "delta": answer},
                {"type": "citations", "references": [citation]},
                {
                    "type": "done",
                    "verification_status": "verified",
                    "agent_type": runtime,
                },
            ]
            return httpx.Response(200, content="\n".join(map(json.dumps, events)))
        return httpx.Response(
            200,
            json={
                "verification_status": "verified",
                "assistant_message": {
                    "content": answer,
                    "agent_type": runtime,
                    "tool_activity": [],
                    "resources": [
                        {"document_name": "definition.pdf", "source_spans": [span]}
                    ],
                },
            },
        )

    with httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    ) as client:
        (row,) = run(
            client,
            dataset,
            2,
            True,
            regimes=["vector"],
            answer_runtimes=["langchain", "langgraph"],
            answer_transports=["sync", "stream"],
        )

    assert cleanup == set(conversations)
    for runtime, turns in conversations.values():
        transport = turns[0][0]
        assert turns == [
            (transport, query) for query in [*question.prior_user_turns, question.query]
        ]
    assert {(runtime, turns[0][0]) for runtime, turns in conversations.values()} == {
        ("langchain", "sync"),
        ("langchain", "stream"),
        ("langgraph", "sync"),
        ("langgraph", "stream"),
    }
    assert len(row["answer_evaluations"]) == 4
    for result in row["answer_evaluations"]:
        assert result["answer"] == question.reference_answer
        assert result["answer_evidence_complete"] is True
        assert result["answer_search_tool_count"] == 0
        assert result["answer_input_tokens"] is None
    assert settings == {"active_agent": "langchain", "retrieval_mode": "hybrid"}


def test_document_metrics_waits_for_queued_indexing_to_complete(monkeypatch):
    question = _definition_question()
    collection_id = uuid4()
    states = iter(["queued", "indexing", "ready"])

    def dispatch(request):
        if request.url.path == f"/collections/{collection_id}/documents":
            return httpx.Response(200, json=[{"id": "doc", "name": "definition.pdf"}])
        assert request.url.params["collection_id"] == str(collection_id)
        state = next(states)
        return httpx.Response(
            200,
            json={
                "status": state,
                "snapshot_available": state == "ready",
                "ontology_version": "expected",
            },
        )

    monkeypatch.setattr(graph_rag, "sleep", lambda seconds: None)
    with httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    ) as client:
        (indexed,) = graph_rag._document_metrics(
            client,
            Dataset(corpus="real", questions=[question]),
            (None, None),
            collection_id=collection_id,
            expected_version="expected",
            require_graph=True,
            wait_seconds=5,
            upload_timings={},
        )

    assert indexed["status"] == "ready"
    assert indexed["snapshot_available"] is True


def test_collection_upload_uses_bulk_endpoint_and_scope_local_empty_check():
    collection_id = uuid4()
    calls = []

    def dispatch(request):
        assert request.url.path == f"/collections/{collection_id}/documents"
        calls.append(request.method)
        if request.method == "GET":
            return httpx.Response(200, json=[])
        assert b'name="files"' in request.content
        return httpx.Response(
            200, json=[{"document": {"document_id": str(uuid4())}, "error": None}]
        )

    with httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    ) as client:
        timings = graph_rag._upload(
            client, {"one.pdf": ["Example."]}, collection_id=collection_id
        )
    assert set(timings) == {"one.pdf"}
    assert calls == ["GET", "POST"]


def test_ontology_quality_penalizes_extra_missing_and_incorrect_structure():
    reference = OntologySchema.model_validate(
        {
            "domain_name": "Reference",
            "classes": [
                {"id": "A", "label": "A"},
                {"id": "B", "label": "B", "parent_id": "A"},
                {"id": "C", "label": "C"},
            ],
            "relations": [
                {"id": "connects", "label": "connects", "domain": "C", "range": "A"},
                {"id": "contains", "label": "contains", "domain": "A", "range": "B"},
            ],
        }
    )
    candidate = OntologySchema.model_validate(
        {
            "domain_name": "Candidate",
            "classes": [
                {"id": "A", "label": "A"},
                {"id": "B", "label": "B", "parent_id": "C"},
                {"id": "C", "label": "C"},
                {"id": "D", "label": "D"},
            ],
            "relations": [
                {"id": "connects", "label": "connects", "domain": "C", "range": "B"},
                {"id": "extra", "label": "extra", "domain": "D", "range": "A"},
            ],
        }
    )
    quality = graph_rag.ontology_quality(candidate, reference)
    assert quality["classes"]["precision"] == 3 / 4
    assert quality["classes"]["recall"] == 1
    assert (
        quality["properties"]["precision"] == quality["properties"]["recall"] == 1 / 2
    )
    assert quality["hierarchy"]["precision"] == quality["hierarchy"]["recall"] == 0
    assert quality["domain_correctness"] == 1
    assert quality["range_correctness"] == quality["domain_range_correctness"] == 0


def test_ontology_quality_perfect_reference_and_undefined_denominators():
    reference = OntologySchema.model_validate_json(
        (
            Path(__file__).parents[1]
            / "benchmarks"
            / "synthetic_ontology_reference.json"
        ).read_bytes()
    )
    quality = graph_rag.ontology_quality(reference, reference)
    for metric in ("classes", "properties", "hierarchy"):
        assert quality[metric]["precision"] == quality[metric]["recall"] == 1
    assert quality["domain_range_correctness"] == 1
    empty_relations = reference.model_copy(update={"relations": []})
    quality = graph_rag.ontology_quality(empty_relations, reference)
    assert quality["properties"]["precision"] is None
    assert quality["properties"]["recall"] == 0
    assert quality["domain_range_correctness"] is None


def test_benchmark_rejects_ontology_change_during_retrieval_and_restores_mode():
    collection_id = uuid4()
    dataset = Dataset.model_validate_json(
        (Path(__file__).parents[1] / "benchmarks" / "synthetic.json").read_bytes()
    )
    dataset.questions = dataset.questions[:1]
    mode, changed = "vector", False

    def dispatch(request):
        nonlocal mode, changed
        if request.url.path == f"/collections/{collection_id}":
            return httpx.Response(
                200, json={"active_ontology_id": str(uuid4()) if changed else None}
            )
        if request.url.path == "/agent-settings":
            if request.method == "PUT":
                mode = json.loads(request.content)["retrieval_mode"]
            return httpx.Response(200, json={"retrieval_mode": mode})
        assert request.url.path == "/retrieval"
        changed = True
        return httpx.Response(
            200,
            json={
                "chunks": [],
                "retrieval_mode": mode,
                "effective_mode": mode,
                "graph_status": None,
                "processing_time_ms": 1,
            },
        )

    with (
        httpx.Client(
            transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
        ) as client,
        pytest.raises(RuntimeError, match="active ontology"),
    ):
        list(
            run(
                client,
                dataset,
                2,
                False,
                collection_id=collection_id,
                regimes=["graph-generic"],
            )
        )
    assert mode == "vector"


def test_collection_benchmark_exports_scoped_version_and_manual_ontology_quality(
    tmp_path, monkeypatch
):
    collection_id, active_id = uuid4(), str(uuid4())
    directory = Path(__file__).parents[1] / "benchmarks"
    dataset = Dataset.model_validate_json((directory / "synthetic.json").read_bytes())
    dataset.questions = dataset.questions[:1]
    source = tmp_path / "dataset.json"
    source.write_text(dataset.model_dump_json(), encoding="utf-8")
    reference_path = directory / "synthetic_ontology_reference.json"
    reference = json.loads(reference_path.read_text(encoding="utf-8"))
    mode = "vector"

    def dispatch(request):
        nonlocal mode
        route = request.url.path
        if route == f"/collections/{collection_id}":
            data = {"active_ontology_id": active_id}
        elif route == f"/collections/{collection_id}/ontologies":
            data = [{"id": active_id, "status": "approved", "schema_json": reference}]
        elif route == f"/collections/{collection_id}/documents":
            data = [
                {"id": str(index), "name": name}
                for index, name in enumerate(dataset.documents)
            ]
        elif route.startswith("/knowledge-graph/documents/"):
            assert request.url.params["collection_id"] == str(collection_id)
            data = {
                "status": "ready",
                "snapshot_available": True,
                "ontology_version": active_id,
            }
        elif route == "/knowledge-graph/stats":
            assert request.url.params["collection_id"] == str(collection_id)
            data = {"available": True, "ontology_version": active_id}
        elif route == "/agent-settings":
            if request.method == "PUT":
                mode = json.loads(request.content)["retrieval_mode"]
            data = {"retrieval_mode": mode}
        else:
            assert route == "/retrieval"
            assert request.url.params["collection_id"] == str(collection_id)
            data = {
                "chunks": [],
                "retrieval_mode": mode,
                "effective_mode": mode,
                "graph_status": None,
                "processing_time_ms": 1,
            }
        return httpx.Response(200, json=data)

    client = httpx.Client(
        transport=httpx.MockTransport(dispatch), base_url="https://test.invalid"
    )
    monkeypatch.setattr(graph_rag.httpx, "Client", lambda **_: client)
    monkeypatch.delenv("GRAPH_BENCH_PASSWORD", raising=False)
    monkeypatch.setattr(
        "sys.argv",
        [
            "graph_rag",
            "--dataset",
            str(source),
            "--output",
            str(tmp_path / "report"),
            "--label",
            "deterministic-scope-test",
            "--collection-id",
            str(collection_id),
            "--expected-ontology-id",
            active_id,
            "--regime",
            "graph-domain",
            "--regime",
            "hybrid-domain",
            "--ontology-reference",
            str(reference_path),
        ],
    )
    graph_rag.main()
    report = json.loads(
        (tmp_path / "report" / "results.json").read_text(encoding="utf-8")
    )
    assert report["configuration"]["collection_id"] == str(collection_id)
    assert report["configuration"]["active_ontology_id"] == active_id
    assert report["configuration"]["ontology_regime"] == "domain"
    assert report["configuration"]["regimes"] == ["graph-domain", "hybrid-domain"]
    assert report["ontology_quality"]["classes"]["recall"] == 1
    assert report["ontology_quality"]["domain_range_correctness"] == 1
