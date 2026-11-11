import csv
import json
from io import BytesIO
from pathlib import Path

import httpx
from pypdf import PdfReader

from benchmarks import graph_rag
from benchmarks.graph_rag import (
    Dataset,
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
