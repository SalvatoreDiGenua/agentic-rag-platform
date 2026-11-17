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
from uuid import UUID

import httpx
from pydantic import BaseModel, Field
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.knowledge_graph.rdf import ONTOLOGY_VERSION
from app.models.ontology import OntologySchema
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


REGIMES = {
    "vector": (RetrievalMode.VECTOR, None),
    "graph-generic": (RetrievalMode.GRAPH, "generic"),
    "hybrid-generic": (RetrievalMode.HYBRID, "generic"),
    "graph-domain": (RetrievalMode.GRAPH, "domain"),
    "hybrid-domain": (RetrievalMode.HYBRID, "domain"),
}


def _set_quality(candidate: set, reference: set) -> dict:
    matched = len(candidate & reference)
    return {
        "precision": matched / len(candidate) if candidate else None,
        "recall": matched / len(reference) if reference else None,
        "matched": matched,
        "proposed": len(candidate),
        "reference": len(reference),
    }


def ontology_quality(candidate: OntologySchema, reference: OntologySchema) -> dict:
    """Deterministic structural comparison against manually aligned local IDs."""
    candidate = OntologySchema.model_validate(candidate)
    reference = OntologySchema.model_validate(reference)
    proposed = {relation.id: relation for relation in candidate.relations}
    annotated = {relation.id: relation for relation in reference.relations}
    matched = set(proposed) & set(annotated)
    return {
        "matching": "exact_local_identifier",
        "classes": _set_quality(
            {item.id for item in candidate.classes},
            {item.id for item in reference.classes},
        ),
        "properties": _set_quality(set(proposed), set(annotated)),
        "hierarchy": _set_quality(
            {(item.id, item.parent_id) for item in candidate.classes if item.parent_id},
            {(item.id, item.parent_id) for item in reference.classes if item.parent_id},
        ),
        "domain_correctness": sum(
            proposed[key].domain == annotated[key].domain for key in matched
        )
        / len(matched)
        if matched
        else None,
        "range_correctness": sum(
            proposed[key].range == annotated[key].range for key in matched
        )
        / len(matched)
        if matched
        else None,
        "domain_range_correctness": sum(
            (proposed[key].domain, proposed[key].range)
            == (annotated[key].domain, annotated[key].range)
            for key in matched
        )
        / len(matched)
        if matched
        else None,
        "matched_properties": len(matched),
    }


def _scope_params(collection_id: UUID | None) -> dict:
    return {"collection_id": str(collection_id)} if collection_id else {}


def _collection_configuration(
    client, collection_id, ontology_regime=None, expected_ontology_id=None
):
    if collection_id is None:
        if ontology_regime is not None or expected_ontology_id is not None:
            raise ValueError("Ontology regimes require --collection-id.")
        return None, None
    collection = _get(client, f"/collections/{collection_id}")
    active = collection.get("active_ontology_id")
    active = str(active) if active else None
    actual = "domain" if active else "generic"
    if ontology_regime is not None and ontology_regime != actual:
        raise RuntimeError(
            "Collection active ontology does not match the requested regime."
        )
    if expected_ontology_id is not None and active != str(expected_ontology_id):
        raise RuntimeError(
            "Collection active ontology does not match --expected-ontology-id."
        )
    return actual, active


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


def answer_reference_metrics(
    citations: list[Reference], expected: list[Reference]
) -> tuple[float | None, bool | None]:
    """Measure gold evidence coverage from answer citations, once per gold item."""
    if not expected:
        return None, None
    matched = sum(
        any(_matches(citation, reference) for citation in citations)
        for reference in expected
    )
    return matched / len(expected), matched == len(expected)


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


def _get(client: httpx.Client, path: str, *, collection_id: UUID | None = None):
    return (
        client.get(path, params=_scope_params(collection_id)).raise_for_status().json()
    )


def _upload(
    client: httpx.Client,
    documents: dict[str, list[str]],
    *,
    collection_id: UUID | None = None,
) -> dict[str, float]:
    path = f"/collections/{collection_id}/documents" if collection_id else "/documents"
    existing = {doc["name"] for doc in _get(client, path)}
    if existing:
        raise RuntimeError(
            "Synthetic upload requires an empty, dedicated benchmark document scope."
        )
    timings = {}
    for name, pages in documents.items():
        pdf = synthetic_pdf(pages)
        started = perf_counter()
        response = client.post(
            path,
            files={
                "files" if collection_id else "file": (name, pdf, "application/pdf")
            },
            headers={"Connection": "close"},
        ).raise_for_status()
        if collection_id and any(
            result.get("error") or result.get("document") is None
            for result in response.json()
        ):
            raise RuntimeError("A benchmark document could not be uploaded.")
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
    collection_id: UUID | None = None,
    expected_version: str | None = None,
    require_graph: bool = False,
):
    names = set(dataset.documents) | {
        ref.document for q in dataset.questions for ref in q.evidence
    }
    docs = _get(
        client,
        f"/collections/{collection_id}/documents" if collection_id else "/documents",
    )
    selected = [doc for doc in docs if doc["name"] in names]
    if len(selected) != len(names) or {doc["name"] for doc in selected} != names:
        raise RuntimeError("Every annotated document must exist exactly once.")
    metrics = []
    deadline = monotonic() + wait_seconds
    for doc in selected:
        path = f"/knowledge-graph/documents/{doc['id']}"
        status = _get(client, path, collection_id=collection_id)
        while (
            status["status"] in ("indexing", "not_indexed", "stale")
            and monotonic() < deadline
        ):
            sleep(2)
            status = _get(client, path, collection_id=collection_id)
        if collection_id is not None and expected_version != status.get(
            "ontology_version"
        ):
            raise RuntimeError("Graph indexing used an unexpected ontology version.")
        if require_graph and (
            status["status"] != "ready" or not status.get("snapshot_available")
        ):
            raise RuntimeError(
                "Collection graph is incomplete; rebuild it before benchmarking graph regimes."
            )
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


def _answer(
    client, question: Question, rates, *, collection_id: UUID | None = None
) -> dict:
    created = (
        client.post("/conversations", params=_scope_params(collection_id))
        .raise_for_status()
        .json()
    )
    path = f"/conversations/{created['id']}"
    started = perf_counter()
    content, citations, done = [], [], None
    completed_searches = {}
    try:
        with client.stream(
            "POST",
            f"{path}/messages/stream",
            params=_scope_params(collection_id),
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
                        if step["name"] == "search_knowledge_base" and step[
                            "status"
                        ] in {"success", "error"}:
                            completed_searches[step["call_id"]] = step
                    case "done":
                        done = event
                    case "error":
                        raise RuntimeError("The conversation stream returned an error.")
        latency = (perf_counter() - started) * 1000
    finally:
        client.delete(path, params=_scope_params(collection_id)).raise_for_status()
    if done is None:
        raise RuntimeError("The conversation stream ended without a result.")

    answer = "".join(content)
    refs = [
        Reference(document=c["filename"], page=c["page_number"], quote=c["text_quote"])
        for c in citations
    ]
    recall, complete = answer_reference_metrics(refs, question.evidence)
    traces = [
        step["result"].splitlines()[0]
        for step in completed_searches.values()
        if step.get("result")
    ]
    effective_modes = list(
        dict.fromkeys(
            trace.split(" → ", 1)[1].split()[0]
            for trace in traces
            if trace.startswith("Retrieval: ") and " → " in trace
        )
    )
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
        if refs and question.evidence
        else None,
        "answer_citation_recall": recall,
        "answer_evidence_complete": complete,
        "answer_citations": [reference.model_dump() for reference in refs],
        "answer_phrase_match": all(
            _normalized(phrase) in _normalized(answer)
            for phrase in question.required_phrases
        )
        and (bool(refs) if question.evidence else not refs),
        "verification_status": done.get("verification_status"),
        "answer_retrieval_traces": traces,
        "answer_search_tool_count": len(completed_searches),
        "answer_effective_modes": effective_modes,
        "answer_agent_type": done.get("agent_type"),
        "answer_input_tokens": input_tokens,
        "answer_output_tokens": output_tokens,
        "answer_token_scope": "total_including_planner",
        "planner_input_tokens": None,
        "planner_output_tokens": None,
        "answer_estimated_cost": _estimate_cost((input_tokens, output_tokens), rates),
    }


def run(
    client,
    dataset: Dataset,
    k: int,
    answers: bool,
    answer_rates=(None, None),
    *,
    collection_id: UUID | None = None,
    ontology_regime: str | None = None,
    expected_ontology_id: UUID | None = None,
    regimes: list[str] | None = None,
) -> Iterable[dict]:
    actual_regime, active_id = _collection_configuration(
        client, collection_id, ontology_regime, expected_ontology_id
    )
    selected = [
        (
            mode,
            f"{mode}-{actual_regime}"
            if mode != RetrievalMode.VECTOR and actual_regime
            else str(mode),
        )
        for mode in RetrievalMode
    ]
    if regimes is not None:
        selected = []
        for regime in dict.fromkeys(regimes):
            mode, required_ontology = REGIMES[regime]
            if required_ontology is not None and required_ontology != actual_regime:
                raise RuntimeError(
                    "Selected regime does not match the active collection ontology; use separate runs after human approval."
                )
            selected.append((mode, regime))
    initial_mode = RetrievalMode(_get(client, "/agent-settings")["retrieval_mode"])
    current_mode = initial_mode
    try:
        for mode, regime in selected:
            if collection_id and _collection_configuration(
                client, collection_id, actual_regime, active_id
            ) != (actual_regime, active_id):
                raise RuntimeError("Collection ontology changed during the benchmark.")
            if mode != current_mode:
                current_mode = mode
                client.put(
                    "/agent-settings", json={"retrieval_mode": mode}
                ).raise_for_status()
            for question in dataset.questions:
                if collection_id and _collection_configuration(
                    client, collection_id, actual_regime, active_id
                ) != (actual_regime, active_id):
                    raise RuntimeError(
                        "Collection ontology changed during the benchmark."
                    )
                start = perf_counter()
                retrieved = (
                    client.post(
                        "/retrieval",
                        params=_scope_params(collection_id),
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
                answer_metrics = (
                    _answer(client, question, answer_rates, collection_id=collection_id)
                    if answers
                    else {}
                )
                if collection_id and _collection_configuration(
                    client, collection_id, actual_regime, active_id
                ) != (actual_regime, active_id):
                    raise RuntimeError(
                        "Collection ontology changed during the benchmark."
                    )
                yield {
                    "question_id": question.id,
                    "category": question.category,
                    "mode": mode,
                    "regime": regime,
                    "ontology_regime": actual_regime,
                    "collection_id": str(collection_id) if collection_id else None,
                    "active_ontology_id": active_id,
                    "effective_mode": retrieved["effective_mode"],
                    "graph_status": retrieved["graph_status"],
                    "retrieval_metric_scope": "raw_retrieval",
                    "precision_at_k": precision,
                    "recall_at_k": recall,
                    "evidence_complete": recall == 1.0 if recall is not None else None,
                    "expected_graph_path": question.graph_path,
                    "retrieval_latency_ms": latency,
                    "evidence_count": len(chunks),
                    "server_latency_ms": retrieved["processing_time_ms"],
                    "retrieved_chunk_ids": [chunk["chunk_id"] for chunk in chunks],
                    **answer_metrics,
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
        "--collection-id",
        type=UUID,
        help="Use one collection for upload, retrieval, answers and graph metrics.",
    )
    parser.add_argument(
        "--ontology-regime",
        choices=("generic", "domain"),
        help="Assert the collection's approved ontology regime.",
    )
    parser.add_argument(
        "--expected-ontology-id",
        type=UUID,
        help="Require this exact active approved domain ontology.",
    )
    parser.add_argument(
        "--regime",
        action="append",
        choices=tuple(REGIMES),
        help="Select a regime; repeat for compatible regimes. Does not approve or switch ontologies.",
    )
    parser.add_argument(
        "--ontology-reference",
        type=Path,
        help="Manually annotated OntologySchema JSON for offline structural quality metrics.",
    )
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
    if args.collection_id is None and (
        args.ontology_regime or args.expected_ontology_id or args.ontology_reference
    ):
        parser.error("Ontology options require --collection-id.")
    if (
        args.regime
        and any(REGIMES[regime][1] is not None for regime in args.regime)
        and args.collection_id is None
    ):
        parser.error("Graph ontology regimes require --collection-id.")
    source = args.dataset.read_bytes()
    dataset = Dataset.model_validate_json(source)
    reference_source = (
        args.ontology_reference.read_bytes() if args.ontology_reference else None
    )
    reference_schema = (
        OntologySchema.model_validate_json(reference_source)
        if reference_source
        else None
    )
    quality = None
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
        actual_regime, active_id = _collection_configuration(
            client, args.collection_id, args.ontology_regime, args.expected_ontology_id
        )
        if args.regime and any(
            REGIMES[regime][1] not in (None, actual_regime) for regime in args.regime
        ):
            parser.error(
                "Selected regimes must match the active collection ontology; run generic and domain evaluations separately."
            )
        if reference_schema:
            if active_id is None:
                parser.error(
                    "--ontology-reference requires an active approved domain ontology."
                )
            proposals = _get(client, f"/collections/{args.collection_id}/ontologies")
            candidate = next(
                (
                    proposal
                    for proposal in proposals
                    if str(proposal["id"]) == active_id
                    and proposal["status"] == "approved"
                ),
                None,
            )
            if candidate is None:
                raise RuntimeError(
                    "The active approved ontology schema is unavailable."
                )
            quality = ontology_quality(
                OntologySchema.model_validate(candidate["schema_json"]),
                reference_schema,
            )
        if args.upload_synthetic:
            if dataset.corpus != "synthetic" or not dataset.documents:
                parser.error(
                    "--upload-synthetic requires a synthetic dataset with documents"
                )
            upload_timings = _upload(
                client, dataset.documents, collection_id=args.collection_id
            )
        indexing = _document_metrics(
            client,
            dataset,
            (args.index_input_rate, args.index_output_rate),
            wait_seconds=args.wait_seconds,
            upload_timings=upload_timings,
            collection_id=args.collection_id,
            expected_version=active_id or ONTOLOGY_VERSION,
            require_graph=bool(
                args.collection_id
                and (
                    args.regime is None
                    or any(
                        REGIMES[regime][0] != RetrievalMode.VECTOR
                        for regime in args.regime
                    )
                )
            ),
        )
        stats = _get(client, "/knowledge-graph/stats", collection_id=args.collection_id)
        if args.collection_id and stats.get("ontology_version") != (
            active_id or ONTOLOGY_VERSION
        ):
            raise RuntimeError("Graph statistics used an unexpected ontology version.")
        agent = _get(client, "/agent-settings")
        rows = list(
            run(
                client,
                dataset,
                args.top_k,
                args.answers,
                (args.answer_input_rate, args.answer_output_rate),
                collection_id=args.collection_id,
                ontology_regime=actual_regime,
                expected_ontology_id=active_id,
                regimes=args.regime,
            )
        )
    args.output.mkdir(parents=True, exist_ok=True)
    report = {
        "configuration": {
            "label": args.label,
            "corpus": dataset.corpus,
            "collection_id": str(args.collection_id) if args.collection_id else None,
            "ontology_regime": actual_regime,
            "active_ontology_id": active_id,
            "regimes": list(dict.fromkeys(row["regime"] for row in rows)),
            "ontology_reference_sha256": hashlib.sha256(reference_source).hexdigest()
            if reference_source
            else None,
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
        "ontology_quality": quality,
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
