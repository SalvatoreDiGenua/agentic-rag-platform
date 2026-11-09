"""Compare Vector RAG, GraphRAG and Hybrid GraphRAG against the live API."""

import argparse
import csv
import hashlib
import json
import os
from collections.abc import Iterable
from io import BytesIO
from pathlib import Path
from time import monotonic, perf_counter, sleep
from typing import Literal

import httpx
from pydantic import BaseModel, Field
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.models.retrieval import RetrievalMode
from app.services.document_structure import normalize_text


class Reference(BaseModel):
    document: str
    page: int = Field(ge=1)
    quote: str | None = None


class Question(BaseModel):
    id: str
    category: Literal[
        "factual",
        "multi_document",
        "multi_hop",
        "relation",
        "condition_exception",
        "insufficient_evidence",
    ]
    query: str
    reference_answer: str
    required_phrases: list[str] = Field(min_length=1)
    evidence: list[Reference]
    graph_path: list[str] = Field(default_factory=list)


class Dataset(BaseModel):
    corpus: Literal["synthetic", "real"]
    documents: dict[str, list[str]] = Field(default_factory=dict)
    questions: list[Question] = Field(min_length=1)


def _normalized(text: str) -> str:
    return normalize_text(text).casefold()


def _matches(candidate: Reference, reference: Reference) -> bool:
    return (candidate.document, candidate.page) == (
        reference.document,
        reference.page,
    ) and (
        reference.quote is None
        or _normalized(reference.quote) in _normalized(candidate.quote or "")
    )


def retrieval_metrics(
    hits: list[list[Reference]], expected: list[Reference], k: int
) -> tuple[float, float | None]:
    covered = set()
    relevant_hits = 0
    for hit in hits[:k]:
        matches = {
            i
            for i, reference in enumerate(expected)
            if any(_matches(span, reference) for span in hit)
        }
        covered.update(matches)
        relevant_hits += bool(matches)
    return relevant_hits / k, len(covered) / len(expected) if expected else None


def _chunks_to_references(chunks: list[dict]) -> list[list[Reference]]:
    return [
        [
            Reference(
                document=chunk["document_name"],
                page=span["page_number"],
                quote=span["text"],
            )
            for span in chunk["source_spans"]
        ]
        if chunk.get("source_spans")
        else [
            Reference(
                document=chunk["document_name"],
                page=chunk["page_number"],
                quote=chunk["text"],
            )
        ]
        if chunk.get("page_number")
        else []
        for chunk in chunks
    ]


def synthetic_pdf(pages: list[str]) -> bytes:
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for text in pages:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream.set_data(f"BT /F1 10 Tf 48 740 Td ({escaped}) Tj ET".encode("ascii"))
        page.replace_contents(stream)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _get(client: httpx.Client, path: str):
    return client.get(path).raise_for_status().json()


def _upload(client: httpx.Client, documents: dict[str, list[str]]) -> dict[str, float]:
    existing = {doc["name"] for doc in _get(client, "/documents")}
    if existing:
        raise RuntimeError(
            "Synthetic upload requires an empty, dedicated benchmark database."
        )
    timings = {}
    for name, pages in documents.items():
        pdf = synthetic_pdf(pages)
        started = perf_counter()
        client.post(
            "/documents",
            files={"file": (name, pdf, "application/pdf")},
            headers={"Connection": "close"},
        ).raise_for_status()
        timings[name] = (perf_counter() - started) * 1000
    return timings


def _estimate_cost(used, rates):
    if None in (*used, *rates):
        return None
    return (
        sum(tokens * rate for tokens, rate in zip(used, rates, strict=True)) / 1_000_000
    )


def _document_metrics(
    client,
    dataset: Dataset,
    rates,
    *,
    wait_seconds: int,
    upload_timings: dict[str, float],
):
    names = set(dataset.documents) | {
        ref.document for q in dataset.questions for ref in q.evidence
    }
    docs = _get(client, "/documents")
    selected = [doc for doc in docs if doc["name"] in names]
    if len(selected) != len(names) or {doc["name"] for doc in selected} != names:
        raise RuntimeError("Every annotated document must exist exactly once.")
    metrics = []
    deadline = monotonic() + wait_seconds
    for doc in selected:
        path = f"/knowledge-graph/documents/{doc['id']}"
        status = _get(client, path)
        while (
            status["status"] in ("indexing", "not_indexed") and monotonic() < deadline
        ):
            sleep(2)
            status = _get(client, path)
        used = status.get("input_tokens"), status.get("output_tokens")
        cost = _estimate_cost(used, rates)
        metrics.append(
            {
                "document": doc["name"],
                **status,
                "estimated_cost": cost,
                "vector_upload_latency_ms": upload_timings.get(doc["name"]),
            }
        )
    return metrics


def _answer(client, question: Question, rates) -> dict:
    created = client.post("/conversations").raise_for_status().json()
    path = f"/conversations/{created['id']}"
    started = perf_counter()
    content, citations, traces, done = [], [], [], None
    try:
        with client.stream(
            "POST",
            f"{path}/messages/stream",
            json={"query": question.query},
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.strip():
                    continue
                event = json.loads(line)
                match event["type"]:
                    case "content":
                        content.append(event["delta"])
                    case "citations":
                        citations.extend(event["references"])
                    case "tool_activity":
                        step = event["step"]
                        if step["name"] == "search_knowledge_base" and step.get(
                            "result"
                        ):
                            traces.append(step["result"].splitlines()[0])
                    case "done":
                        done = event
                    case "error":
                        raise RuntimeError("The conversation stream returned an error.")
        latency = (perf_counter() - started) * 1000
    finally:
        client.delete(path).raise_for_status()
    if done is None:
        raise RuntimeError("The conversation stream ended without a result.")

    answer = "".join(content)
    refs = [
        Reference(document=c["filename"], page=c["page_number"], quote=c["text_quote"])
        for c in citations
    ]
    usage = done.get("token_usage", {})
    input_tokens, output_tokens = (
        (
            sum(model["input_tokens"] for model in usage.values()),
            sum(model["output_tokens"] for model in usage.values()),
        )
        if usage
        else (None, None)
    )
    return {
        "answer": answer,
        "answer_latency_ms": latency,
        "citation_accuracy": sum(
            any(_matches(cite, ref) for ref in question.evidence) for cite in refs
        )
        / len(refs)
        if refs
        else None,
        "answer_phrase_match": all(
            _normalized(phrase) in _normalized(answer)
            for phrase in question.required_phrases
        )
        and (bool(refs) if question.evidence else not refs),
        "verification_status": done.get("verification_status"),
        "answer_retrieval_traces": traces,
        "answer_input_tokens": input_tokens,
        "answer_output_tokens": output_tokens,
        "answer_estimated_cost": _estimate_cost((input_tokens, output_tokens), rates),
    }


def run(
    client, dataset: Dataset, k: int, answers: bool, answer_rates=(None, None)
) -> Iterable[dict]:
    initial_mode = RetrievalMode(_get(client, "/agent-settings")["retrieval_mode"])
    current_mode = initial_mode
    try:
        for mode in RetrievalMode:
            if mode != current_mode:
                current_mode = mode
                client.put(
                    "/agent-settings", json={"retrieval_mode": mode}
                ).raise_for_status()
            for question in dataset.questions:
                start = perf_counter()
                retrieved = (
                    client.post(
                        "/retrieval",
                        json={"query": question.query, "top_k": k, "rerank": True},
                    )
                    .raise_for_status()
                    .json()
                )
                latency = (perf_counter() - start) * 1000
                if retrieved["retrieval_mode"] != mode:
                    raise RuntimeError(
                        "The global retrieval mode changed during the benchmark."
                    )
                chunks = retrieved["chunks"]
                precision, recall = retrieval_metrics(
                    _chunks_to_references(chunks), question.evidence, k
                )
                yield {
                    "question_id": question.id,
                    "category": question.category,
                    "mode": mode,
                    "effective_mode": retrieved["effective_mode"],
                    "graph_status": retrieved["graph_status"],
                    "precision_at_k": precision,
                    "recall_at_k": recall,
                    "retrieval_latency_ms": latency,
                    "evidence_count": len(chunks),
                    "server_latency_ms": retrieved["processing_time_ms"],
                    "retrieved_chunk_ids": [chunk["chunk_id"] for chunk in chunks],
                    **(_answer(client, question, answer_rates) if answers else {}),
                }
    finally:
        if current_mode != initial_mode:
            client.put(
                "/agent-settings", json={"retrieval_mode": initial_mode}
            ).raise_for_status()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--dataset", type=Path, default=Path(__file__).with_name("synthetic.json")
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--top-k", type=int, choices=range(1, 51), default=10, metavar="1..50"
    )
    parser.add_argument(
        "--label", required=True, help="Identify the model and corpus configuration."
    )
    parser.add_argument(
        "--answers",
        action="store_true",
        help="Run the configured agent in fresh conversations.",
    )
    parser.add_argument("--upload-synthetic", action="store_true")
    parser.add_argument(
        "--wait-seconds", type=int, default=0, help="Wait for automatic graph indexing."
    )
    parser.add_argument(
        "--index-input-rate", type=float, help="Cost per million input tokens."
    )
    parser.add_argument(
        "--index-output-rate", type=float, help="Cost per million output tokens."
    )
    parser.add_argument(
        "--answer-input-rate", type=float, help="Cost per million input tokens."
    )
    parser.add_argument(
        "--answer-output-rate", type=float, help="Cost per million output tokens."
    )
    args = parser.parse_args()
    source = args.dataset.read_bytes()
    dataset = Dataset.model_validate_json(source)
    upload_timings = {}
    with httpx.Client(base_url=args.base_url, timeout=180) as client:
        if password := os.getenv("GRAPH_BENCH_PASSWORD"):
            client.post(
                "/auth/login",
                json={
                    "username": os.getenv("GRAPH_BENCH_USERNAME", "admin"),
                    "password": password,
                },
            ).raise_for_status()
        if args.upload_synthetic:
            if dataset.corpus != "synthetic" or not dataset.documents:
                parser.error(
                    "--upload-synthetic requires a synthetic dataset with documents"
                )
            upload_timings = _upload(client, dataset.documents)
        indexing = _document_metrics(
            client,
            dataset,
            (args.index_input_rate, args.index_output_rate),
            wait_seconds=args.wait_seconds,
            upload_timings=upload_timings,
        )
        stats = _get(client, "/knowledge-graph/stats")
        agent = _get(client, "/agent-settings")
        rows = list(
            run(
                client,
                dataset,
                args.top_k,
                args.answers,
                (args.answer_input_rate, args.answer_output_rate),
            )
        )
    args.output.mkdir(parents=True, exist_ok=True)
    report = {
        "configuration": {
            "label": args.label,
            "corpus": dataset.corpus,
            "top_k": args.top_k,
            "dataset_sha256": hashlib.sha256(source).hexdigest(),
            "agent": agent,
            "graph": stats,
            "index_rates_per_million": [args.index_input_rate, args.index_output_rate],
            "answer_rates_per_million": [
                args.answer_input_rate,
                args.answer_output_rate,
            ],
        },
        "indexing": indexing,
        "results": rows,
    }
    (args.output / "results.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for name, records in (("retrieval", rows), ("indexing", indexing)):
        if records:
            with (args.output / f"{name}.csv").open(
                "w", newline="", encoding="utf-8"
            ) as file:
                writer = csv.DictWriter(file, fieldnames=list(records[0]))
                writer.writeheader()
                for row in records:
                    writer.writerow(
                        {
                            key: json.dumps(value, ensure_ascii=False)
                            if isinstance(value, list)
                            else value
                            for key, value in row.items()
                        }
                    )


if __name__ == "__main__":
    main()
