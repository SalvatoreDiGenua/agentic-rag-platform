import csv
import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from pypdf import PdfReader

from app.models.ontology import OntologySchema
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
    pages = ["The Brake (B) is required.", "The path is A\\B."]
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
    assert len(report["results"]) == 3
    assert all(row["estimated_cost"] == 0.004 for row in report["indexing"])
    for filename, count in [("retrieval.csv", 3), ("indexing.csv", 2)]:
        with (output / filename).open(encoding="utf-8", newline="") as csv_file:
            assert len(list(csv.DictReader(csv_file))) == count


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
