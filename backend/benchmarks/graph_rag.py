# Le stesse domande e fonti attese sono usate per confrontare retrieval vettoriale, a
# grafo e ibrido tramite l'API effettiva.

"""Compare Vector RAG, GraphRAG and Hybrid GraphRAG against the live API."""

import argparse
import csv
import hashlib
import json
import os
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from contextlib import ExitStack, contextmanager
from datetime import timedelta
from io import BytesIO
from itertools import product
from pathlib import Path
from statistics import mean
from textwrap import wrap
from time import monotonic, perf_counter, sleep
from typing import TYPE_CHECKING, Literal
from uuid import UUID

import httpx
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.knowledge_graph.rdf import ONTOLOGY_VERSION
from app.models.agent_settings import AgentType
from app.models.conversation import ConversationMessage
from app.models.ontology import OntologySchema
from app.models.retrieval import RetrievalMode
from app.services.document_structure import normalize_text
from benchmarks.dataset import Dataset, Question, Reference
from benchmarks.reporting import git_revision, nearest_rank

if TYPE_CHECKING:
    from app.repositories.conversation.repository import ConversationRepository
    from benchmarks.rag_quality import GoldHistoryTurn, GoldQuestion, GoldSet


type AnswerTransport = Literal["sync", "stream"]
type HistorySeeder = Callable[[UUID, tuple[GoldHistoryTurn, ...]], None]


REGIMES = {
    "vector": (RetrievalMode.VECTOR, None),
    "graph-generic": (RetrievalMode.GRAPH, "generic"),
    "hybrid-generic": (RetrievalMode.HYBRID, "generic"),
    "graph-domain": (RetrievalMode.GRAPH, "domain"),
    "hybrid-domain": (RetrievalMode.HYBRID, "domain"),
}
_QUALIFICATION_API = "http://127.0.0.1:58000"
_QUALIFICATION_DSN = (
    "postgresql+psycopg://usability_test:usability_local_test"
    "@127.0.0.1:55434/usability_ingestion_test"
)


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


# La copertura della risposta conta ciascuna fonte attesa una volta, anche quando
# compare in più citazioni.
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


def reciprocal_rank(
    chunks: list[list[Reference]], relevant: list[Reference]
) -> float | None:
    if not relevant:
        return None
    for rank, spans in enumerate(chunks, 1):
        if any(_matches(span, reference) for span in spans for reference in relevant):
            return 1 / rank
    return 0.0


def _chunks_to_references(chunks: list[dict]) -> list[list[Reference]]:
    return [
        [
            Reference(
                document=chunk["document_name"],
                page=span["page_number"],
                quote=span["text"],
                document_id=chunk.get("document_id"),
            )
            for span in chunk["source_spans"]
        ]
        if chunk.get("source_spans")
        else [
            Reference(
                document=chunk["document_name"],
                page=chunk["page_number"],
                quote=chunk["text"],
                document_id=chunk.get("document_id"),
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
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    for text in pages:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        lines = [
            line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            for line in wrap(
                text, width=88, break_long_words=False, break_on_hyphens=False
            )
        ]
        commands = " T* ".join(f"({line}) Tj" for line in lines)
        stream.set_data(f"BT /F1 10 Tf 12 TL 48 740 Td {commands} ET".encode("cp1252"))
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
    names = set(dataset.documents).union(
        *(q.annotated_documents for q in dataset.questions)
    )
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
            status["status"] in ("queued", "indexing", "not_indexed", "stale")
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


class _AnswerStreamError(RuntimeError):
    def __init__(self, reason: str, observed: dict, steps: list[dict]):
        super().__init__(reason)
        self.reason = reason
        self.observed = observed
        self.steps = steps


def _send_turn(
    client,
    path: str,
    query: str,
    scope: dict,
    transport: AnswerTransport,
    started: float,
):
    if transport == "sync":
        response = (
            client.post(path, params=scope, data={"query": query})
            .raise_for_status()
            .json()
        )
        assistant = response["assistant_message"]
        refs = [
            ref
            for spans in _chunks_to_references(assistant.get("resources", []))
            for ref in spans
        ]
        return (
            assistant["content"],
            refs,
            {
                "verification_status": response.get("verification_status"),
                "agent_type": assistant.get("agent_type"),
                "token_usage": response.get("token_usage"),
                "user_message_id": response.get("user_message", {}).get("id"),
            },
            assistant.get("tool_activity"),
        )

    content, citations, steps, done = [], [], [], None
    observed = {}
    with client.stream(
        "POST", f"{path}/stream", params=scope, json={"query": query}
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                raise _AnswerStreamError("invalid_event", observed, steps) from None
            match event["type"]:
                case "content":
                    if "answer_first_content_ms" not in observed:
                        observed["answer_first_content_ms"] = (
                            perf_counter() - started
                        ) * 1000
                    content.append(event["delta"])
                case "citations":
                    citations.extend(event["references"])
                case "tool_activity":
                    if "answer_first_tool_ms" not in observed:
                        observed["answer_first_tool_ms"] = (
                            perf_counter() - started
                        ) * 1000
                    steps.append(event["step"])
                case "done":
                    done = event
                    observed["answer_done_ms"] = (perf_counter() - started) * 1000
                    break
                case "error":
                    raise _AnswerStreamError("stream_error", observed, steps)
    if done is None:
        raise _AnswerStreamError("missing_done", observed, steps)
    refs = [
        Reference(
            document=c["filename"],
            page=c["page_number"],
            quote=c["text_quote"],
            document_id=c.get("document_id"),
        )
        for c in citations
    ]
    return "".join(content), refs, {**done, **observed}, steps


def _answer(
    client,
    question: Question,
    rates,
    *,
    collection_id: UUID | None = None,
    transport: AnswerTransport = "stream",
    runtime: AgentType | None = None,
    gold: "GoldQuestion | None" = None,
    document_hashes: Mapping[UUID, str] | None = None,
    seed_history: HistorySeeder | None = None,
    continue_on_error: bool = False,
) -> dict:
    scope = _scope_params(collection_id)
    if gold is not None and document_hashes is None:
        raise ValueError("Native gold scoring requires the scoped document inventory.")
    conversation_id = None
    answer, refs, done, steps = None, [], {}, None
    error, outcome, cleanup_error = None, "completed", None
    started = perf_counter()
    try:
        created = client.post("/conversations", params=scope).raise_for_status().json()
        conversation_id = created["id"]
        path = f"/conversations/{conversation_id}"
        if seed_history is not None:
            if gold is None:
                raise ValueError("Fixed history requires the native gold question.")
            seed_history(UUID(conversation_id), tuple(gold.prior_turns))
        else:
            for query in question.prior_user_turns:
                _, _, prior, _ = _send_turn(
                    client, f"{path}/messages", query, scope, transport, perf_counter()
                )
                if runtime is not None and prior.get("agent_type") != runtime:
                    raise RuntimeError("The conversation used an unexpected runtime.")
        started = perf_counter()
        answer, refs, done, steps = _send_turn(
            client, f"{path}/messages", question.query, scope, transport, started
        )
        if runtime is not None and done.get("agent_type") != runtime:
            raise RuntimeError("The conversation used an unexpected runtime.")
    except (_AnswerStreamError, httpx.HTTPError) as exc:
        if not continue_on_error:
            raise
        if isinstance(exc, _AnswerStreamError):
            error, done, steps = exc.reason, exc.observed, exc.steps
            outcome = "interrupted" if error == "missing_done" else "failed"
        else:
            error, outcome = "http_error", "failed"
    finally:
        latency = (perf_counter() - started) * 1000
        if conversation_id is not None:
            try:
                client.delete(path, params=scope).raise_for_status()
            except httpx.HTTPError:
                if not continue_on_error:
                    raise
                cleanup_error = "http_error"

    refs = list(
        {
            (ref.document_id, ref.document, ref.page, ref.quote): ref for ref in refs
        }.values()
    )
    hashes = document_hashes or {}
    if gold is not None and any(ref.document_id not in hashes for ref in refs):
        if not continue_on_error:
            raise RuntimeError(
                "The answer cited a document outside the scoped inventory."
            )
        outcome, error = "failed", "unscoped_citation_identity"
        answer, refs = None, []
    expected = [] if question.expected_abstention else question.evidence
    citation_accuracy = None
    if outcome != "completed":
        recall, complete = None, None
    elif gold is not None:
        from benchmarks.rag_quality import GoldEvidence, score_evidence

        anchors = [
            [
                GoldEvidence(
                    document_sha256=hashes[ref.document_id],
                    page_number=ref.page,
                    quote=ref.quote,
                )
            ]
            if ref.quote and ref.quote.strip()
            else []
            for ref in refs
        ]
        score = score_evidence(gold.evidence, anchors, k=max(1, len(anchors)))
        recall, complete = score.recall, score.all_evidence_found
        if anchors and gold.evidence:
            citation_accuracy = sum(
                bool(score_evidence(gold.evidence, [candidate], k=1).recall)
                for candidate in anchors
            ) / len(anchors)
    else:
        recall, complete = answer_reference_metrics(refs, expected)
        if refs and expected:
            citation_accuracy = sum(
                any(_matches(cite, ref) for ref in expected) for cite in refs
            ) / len(refs)
    completed_searches = {
        step["call_id"]: step
        for step in steps or []
        if step["name"] == "search_knowledge_base"
        and step["status"] in {"success", "error"}
    }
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
    usage = done.get("token_usage")
    input_tokens, output_tokens = (
        (
            sum(model["input_tokens"] for model in usage.values()),
            sum(model["output_tokens"] for model in usage.values()),
        )
        if usage
        else (None, None)
    )
    status = done.get("verification_status")
    first_content = done.get("answer_first_content_ms")
    verified_content = outcome == "completed" and status in {
        "verified",
        "partial_verified",
    }
    abstained = (
        status == "insufficient_evidence"
        if outcome == "completed" and status is not None
        else None
    )
    return {
        "answer": answer,
        "answer_transport": transport,
        "answer_requested_agent_type": runtime,
        "answer_latency_ms": latency,
        "answer_first_tool_ms": done.get("answer_first_tool_ms"),
        "answer_first_content_ms": first_content,
        "answer_done_ms": done.get("answer_done_ms"),
        "answer_verified_content_ms": first_content if verified_content else None,
        "answer_fallback_content_ms": first_content
        if outcome == "completed" and not verified_content
        else None,
        "answer_outcome": outcome,
        "answer_error": error,
        "answer_cleanup_error": cleanup_error,
        "conversation_id": conversation_id,
        "user_message_id": done.get("user_message_id"),
        "citation_accuracy": citation_accuracy,
        "answer_citation_recall": recall,
        "answer_evidence_complete": complete,
        "answer_citations": [
            reference.model_dump(mode="json", exclude_none=True) for reference in refs
        ],
        "answer_phrase_match": (
            all(
                _normalized(phrase) in _normalized(answer)
                for phrase in (
                    gold.required_phrases
                    if gold is not None
                    else question.required_phrases
                )
            )
            and bool(refs) == bool(gold.evidence if gold is not None else expected)
        )
        if answer is not None and not question.expected_abstention
        else None,
        "verification_status": status,
        "answer_abstained": abstained,
        "answer_abstention_correct": (
            abstained == question.expected_abstention if abstained is not None else None
        ),
        "answer_retrieval_traces": traces,
        "answer_search_tool_count": len(completed_searches)
        if steps is not None
        else None,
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
    split: Literal["dev", "test"] | None = None,
    answer_runtimes: list[AgentType] | None = None,
    answer_transports: list[AnswerTransport] | None = None,
    agent_gold: "Mapping[str, GoldQuestion] | None" = None,
    document_hashes: Mapping[UUID, str] | None = None,
    seed_history: HistorySeeder | None = None,
    continue_on_error: bool = False,
    profile: str | None = None,
    repetition: int = 1,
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
    initial = _get(client, "/agent-settings")
    settings = {"retrieval_mode": initial["retrieval_mode"]}
    if answer_runtimes:
        settings["active_agent"] = initial["active_agent"]
    previous = settings.copy()
    variants = (
        list(
            product(
                dict.fromkeys(answer_runtimes or [None]),
                dict.fromkeys(answer_transports or ["stream"]),
            )
        )
        if answers
        else []
    )

    def update_settings(**changes) -> None:
        changes = {
            key: value for key, value in changes.items() if settings[key] != value
        }
        if changes:
            settings.update(changes)
            response = (
                client.put("/agent-settings", json=changes).raise_for_status().json()
            )
            if any(response.get(key) != value for key, value in changes.items()):
                raise RuntimeError("The benchmark settings did not take effect.")

    try:
        for mode, regime in selected:
            if collection_id and _collection_configuration(
                client, collection_id, actual_regime, active_id
            ) != (actual_regime, active_id):
                raise RuntimeError("Collection ontology changed during the benchmark.")
            update_settings(retrieval_mode=mode)
            for question in dataset.questions:
                if split is not None and question.split != split:
                    continue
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
                hit_references = _chunks_to_references(chunks)
                expected = [] if question.expected_abstention else question.evidence
                precision, recall = retrieval_metrics(hit_references, expected, k)
                evaluations = []
                gold = agent_gold[question.id] if agent_gold is not None else None
                for runtime, transport in variants:
                    if runtime is not None:
                        update_settings(active_agent=runtime)
                    evaluations.append(
                        _answer(
                            client,
                            question,
                            answer_rates,
                            collection_id=collection_id,
                            runtime=runtime,
                            transport=transport,
                            gold=gold,
                            document_hashes=document_hashes,
                            seed_history=seed_history,
                            continue_on_error=continue_on_error,
                        )
                    )
                if collection_id and _collection_configuration(
                    client, collection_id, actual_regime, active_id
                ) != (actual_regime, active_id):
                    raise RuntimeError(
                        "Collection ontology changed during the benchmark."
                    )
                yield {
                    "question_id": question.id,
                    "profile": profile,
                    "repetition": repetition,
                    "family_id": question.family_id or question.id,
                    "split": question.split,
                    "category": question.category,
                    "primary_group": question.primary_group,
                    "source_documents": sorted(question.annotated_documents),
                    "prior_user_turn_count": len(gold.prior_turns)
                    if seed_history is not None and gold is not None
                    else len(question.prior_user_turns),
                    "expected_abstention": question.expected_abstention,
                    "mode": mode,
                    "requested_mode": mode,
                    "regime": regime,
                    "ontology_regime": actual_regime,
                    "collection_id": str(collection_id) if collection_id else None,
                    "active_ontology_id": active_id,
                    "effective_mode": retrieved["effective_mode"],
                    "graph_status": retrieved["graph_status"],
                    "retrieval_metric_scope": "raw_retrieval",
                    "precision_at_k": precision,
                    "recall_at_k": recall,
                    "reciprocal_rank": reciprocal_rank(hit_references[:k], expected),
                    "evidence_complete": recall == 1.0 if recall is not None else None,
                    "expected_graph_path": question.graph_path,
                    "retrieval_latency_ms": latency,
                    "evidence_count": len(chunks),
                    "server_latency_ms": retrieved["processing_time_ms"],
                    "retrieved_chunk_ids": [chunk["chunk_id"] for chunk in chunks],
                    "answer_evaluations": evaluations,
                    **(evaluations[0] if len(evaluations) == 1 else {}),
                }
    finally:
        update_settings(**previous)


_RETRIEVAL_METRICS = {
    "precision_at_k": "precision_at_k",
    "recall_at_k": "recall_at_k",
    "mrr": "reciprocal_rank",
    "retrieval_latency_ms": "retrieval_latency_ms",
    "server_latency_ms": "server_latency_ms",
}
_ANSWER_METRICS = {
    "citation_recall": "answer_citation_recall",
    "evidence_complete": "answer_evidence_complete",
    "phrase_match": "answer_phrase_match",
    "abstention_correct": "answer_abstention_correct",
    "latency_ms": "answer_latency_ms",
    "first_tool_ms": "answer_first_tool_ms",
    "first_content_ms": "answer_first_content_ms",
    "verified_content_ms": "answer_verified_content_ms",
    "fallback_content_ms": "answer_fallback_content_ms",
    "done_ms": "answer_done_ms",
    "search_tool_count": "answer_search_tool_count",
    "input_tokens": "answer_input_tokens",
    "output_tokens": "answer_output_tokens",
}
_PHASE_METRICS = (
    "turn_ms",
    "routing_ms",
    "planner_ms",
    "grading_ms",
    "grounding_ms",
    "page_read_ms",
    "tool_calls",
    "tool_calls_completed",
    "tool_calls_failed",
    "routing_calls",
    "planner_calls",
    "grading_calls",
    "grounding_calls",
    "grounding_submissions",
    "retrieval_attempts",
    "page_reads",
    "langgraph_model_calls",
    "langchain_model_calls",
    "page_reuse_hits",
    "grade_reuse_hits",
    "page_reuse_eligible",
    "grade_reuse_eligible",
    "input_tokens",
    "output_tokens",
)


def _outcome_rates(rows: list[dict]) -> dict[str, float]:
    return (
        {
            outcome: sum(row.get("answer_outcome") == outcome for row in rows)
            / len(rows)
            for outcome in ("completed", "failed", "interrupted")
        }
        if rows
        else {}
    )


def _metric_summary(rows: list[dict], fields: dict[str, str]) -> dict:
    result = {"case_count": len(rows)}
    for metric, field in fields.items():
        values = [row[field] for row in rows if row.get(field) is not None]
        result[metric] = {
            "mean": mean(values) if values else None,
            "observed": len(values),
            **({"p95": nearest_rank(values)} if metric.endswith("_ms") else {}),
        }
    if fields is _ANSWER_METRICS:
        result["outcome_rates"] = _outcome_rates(rows)
    return result


def _group_summary(rows: list[dict], fields: dict[str, str]) -> dict:
    summary = {"overall": _metric_summary(rows, fields)}
    for field in (
        "split",
        "category",
        "primary_group",
        "family_id",
        "expected_abstention",
    ):
        groups = defaultdict(list)
        for row in rows:
            if row.get(field) is not None:
                groups[str(row[field])].append(row)
        summary[f"by_{field}"] = {
            group: _metric_summary(members, fields) for group, members in groups.items()
        }
    return summary


def summarize(rows: list[dict]) -> dict:
    by_regime = defaultdict(set)
    for row in rows:
        by_regime[row["regime"]].add(row["question_id"])
    paired = set.intersection(*by_regime.values()) if by_regime else set()
    result = {
        "paired_question_ids": sorted(paired),
        "by_regime": {},
        "answers_by_regime": {},
    }
    for regime in by_regime:
        matched = [
            row
            for row in rows
            if row["regime"] == regime and row["question_id"] in paired
        ]
        result["by_regime"][regime] = _group_summary(matched, _RETRIEVAL_METRICS)
        variants = defaultdict(list)
        for row in matched:
            for evaluation in row.get("answer_evaluations", []):
                runtime = (
                    evaluation["answer_requested_agent_type"]
                    or evaluation["answer_agent_type"]
                )
                variant = f"{runtime or 'configured'}/{evaluation['answer_transport']}"
                variants[variant].append({**row, **evaluation})
        if variants:
            result["answers_by_regime"][regime] = {
                variant: _group_summary(cases, _ANSWER_METRICS)
                for variant, cases in variants.items()
            }
    return result


def _join_phase_metrics(report: dict, lines: Iterable[str]) -> dict:
    by_user_message, by_conversation = {}, {}
    prefix = "conversation_phase_metrics "
    for line in lines:
        body = line if line.startswith(prefix) else line.partition(" - ")[2]
        if not body.startswith(prefix):
            continue
        metric = json.loads(body.removeprefix(prefix))
        if identifier := metric.get("user_message_id"):
            by_user_message[identifier] = metric
        if identifier := metric.get("conversation_id"):
            by_conversation[identifier] = metric

    configuration = report["configuration"]
    profile = configuration.get("profile") or configuration["label"]
    repetition = configuration.get("repetition", 1)
    joined = []
    groups = defaultdict(list)
    for row in report["results"]:
        regime = row["regime"]
        for answer in row["answer_evaluations"]:
            runtime = (
                answer.get("answer_requested_agent_type")
                or answer.get("answer_agent_type")
                or "configured"
            )
            outcome = answer["answer_outcome"]
            user_message_id = answer.get("user_message_id")
            conversation_id = answer.get("conversation_id")
            transport = answer.get("answer_transport")
            phase = (
                by_user_message.get(user_message_id)
                if outcome == "completed"
                else by_conversation.get(conversation_id)
            )
            entry = {
                "question_id": row["question_id"],
                "profile": profile,
                "repetition": repetition,
                "runtime": runtime,
                "regime": regime,
                "answer_transport": transport,
                "answer_outcome": outcome,
                "user_message_id": user_message_id,
                "conversation_id": conversation_id,
                "phase_metrics": phase,
            }
            joined.append(entry)
            groups[f"{regime}/{runtime}/{transport or 'configured'}"].append(entry)

    fields = {field: field for field in _PHASE_METRICS}
    summary = {}
    for group, rows in groups.items():
        matched = sum(row["phase_metrics"] is not None for row in rows)
        summary[group] = {
            **_metric_summary([row["phase_metrics"] or {} for row in rows], fields),
            "matched": matched,
            "missing": len(rows) - matched,
            "outcome_rates": _outcome_rates(rows),
        }
    return {
        "profile": profile,
        "repetition": repetition,
        "results": joined,
        "summary": summary,
    }


def _named_model(value: str) -> tuple[str, str]:
    role, separator, label = value.partition("=")
    roles = {
        "chat",
        "embedding",
        "reranker",
        "ontology",
        "extraction",
        "grounding",
        "planner",
    }
    if not separator or role not in roles or not label.strip():
        raise argparse.ArgumentTypeError(
            "Provide a known model role and a model label as ROLE=NAME."
        )
    return role, label.strip()


def _seed_fixed_history(
    repository: "ConversationRepository",
    conversation_id: UUID,
    collection_id: UUID,
    turns: "tuple[GoldHistoryTurn, ...]",
) -> None:
    conversation = repository.get(conversation_id)
    if (
        conversation is None
        or conversation.collection_id != collection_id
        or conversation.messages
    ):
        raise RuntimeError(
            "Fixed history requires a fresh conversation in the qualification collection."
        )
    for index, turn in enumerate(turns):
        for offset, (role, content) in enumerate(
            (("user", turn.user), ("assistant", turn.assistant))
        ):
            timestamp = conversation.created_at - timedelta(
                microseconds=2 * (len(turns) - index) - offset
            )
            repository.add_message(
                conversation_id,
                ConversationMessage(
                    id=None,
                    conversation_id=conversation_id,
                    role=role,
                    content=content,
                    created_at=timestamp,
                ),
            )


@contextmanager
def _qualification_answers(client, collection_id: UUID, gold: "GoldSet", split):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.database import initialize_db  # noqa: F401 - register all ORM models.
    from app.database.collection import CollectionModel
    from app.repositories.conversation.postgres import PostgresConversationRepository
    from benchmarks.rag_quality import collection_inventory

    dsn = os.getenv("TEST_DATABASE_URL")
    if (
        dsn != _QUALIFICATION_DSN
        or str(client.base_url).rstrip("/") != _QUALIFICATION_API
    ):
        raise ValueError(
            "Native agent evaluation requires the dedicated qualification API and test database."
        )
    engine = create_engine(dsn)
    try:
        with Session(engine) as session:
            collection = session.get(CollectionModel, collection_id)
            inventory = collection_inventory(session, collection_id)
            api_collection = _get(client, f"/collections/{collection_id}")
            api_documents = _get(client, f"/collections/{collection_id}/documents")
            if (
                collection is None
                or api_collection["id"] != str(collection_id)
                or api_collection["name"] != collection.name
                or {UUID(doc["id"]): doc["name"] for doc in api_documents}
                != {identifier: doc.name for identifier, doc in inventory.items()}
            ):
                raise ValueError(
                    "The API and test database do not share the selected collection."
                )
            if Counter(doc.sha256 for doc in inventory.values()) != Counter(
                doc.sha256 for doc in gold.selected_documents(split)
            ):
                raise ValueError(
                    "The selected collection differs from the native gold corpus."
                )

        def seed(conversation_id, turns):
            with Session(engine) as session:
                _seed_fixed_history(
                    PostgresConversationRepository(session),
                    conversation_id,
                    collection_id,
                    turns,
                )

        yield {identifier: doc.sha256 for identifier, doc in inventory.items()}, seed
    finally:
        engine.dispose()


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
    parser.add_argument("--label", help="Identify the model and corpus configuration.")
    parser.add_argument(
        "--phase-metrics-log",
        type=Path,
        help="Join a captured backend log to an existing results.json in --output.",
    )
    parser.add_argument(
        "--answers",
        action="store_true",
        help="Run the configured agent in fresh conversations.",
    )
    parser.add_argument(
        "--agent-gold", type=Path, help="Native document-anchored gold manifest."
    )
    parser.add_argument(
        "--seed-fixed-history",
        action="store_true",
        help="Seed annotated turns into the dedicated test database.",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="Keep failed answer turns in the report and run the remaining cases.",
    )
    parser.add_argument(
        "--profile", help="Profile key for paired repetitions. Defaults to --label."
    )
    parser.add_argument(
        "--repetition",
        type=int,
        default=1,
        help="One-based repetition within a profile.",
    )
    parser.add_argument(
        "--answer-runtime",
        type=AgentType,
        choices=tuple(AgentType),
        action="append",
        help="Select a runtime for --answers. Repeat to compare runtimes.",
    )
    parser.add_argument(
        "--answer-transport",
        choices=("sync", "stream"),
        action="append",
        help="Select a transport for --answers. Repeat to compare transports. Default: stream.",
    )
    parser.add_argument(
        "--split", choices=("dev", "test"), help="Evaluate only this fixture split."
    )
    parser.add_argument(
        "--commit",
        help="Source revision to record when Git cannot read the checkout.",
    )
    parser.add_argument(
        "--model",
        type=_named_model,
        action="append",
        metavar="ROLE=NAME",
        help="Record the model used for a role as a credential-free label. Repeat for multiple roles.",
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
    if args.phase_metrics_log:
        report = json.loads((args.output / "results.json").read_text(encoding="utf-8"))
        with args.phase_metrics_log.open(encoding="utf-8") as lines:
            joined = _join_phase_metrics(report, lines)
        (args.output / "phase-metrics.json").write_text(
            json.dumps(joined, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return
    if not args.label:
        parser.error("--label is required for a benchmark run.")
    if (args.answer_runtime or args.answer_transport) and not args.answers:
        parser.error("--answer-runtime and --answer-transport require --answers.")
    if args.repetition < 1:
        parser.error("--repetition must be positive.")
    if args.seed_fixed_history and args.agent_gold is None:
        parser.error("--seed-fixed-history requires --agent-gold.")
    if args.agent_gold and (
        not args.answers
        or args.collection_id is None
        or args.upload_synthetic
        or args.base_url.rstrip("/") != _QUALIFICATION_API
        or os.getenv("TEST_DATABASE_URL") != _QUALIFICATION_DSN
    ):
        parser.error(
            "--agent-gold requires --answers, a scoped preloaded collection, and the dedicated qualification API and test database."
        )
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
    if args.split and not any(
        question.split == args.split for question in dataset.questions
    ):
        parser.error("The dataset has no questions in the selected split.")
    gold_manifest = None
    gold_questions = None
    if args.agent_gold:
        from benchmarks.rag_quality import load_gold

        gold_manifest = load_gold(args.agent_gold)
        gold_questions = {
            q.id: q
            for q in gold_manifest.questions
            if not args.split or q.split == args.split
        }
        selected = {
            q.id: q
            for q in dataset.questions
            if not args.split or q.split == args.split
        }
        if selected.keys() != gold_questions.keys() or any(
            q.query != gold_questions[q.id].query
            or q.split != gold_questions[q.id].split
            or q.expected_abstention == gold_questions[q.id].answerable
            for q in selected.values()
        ):
            parser.error(
                "Selected dataset questions differ from the native gold manifest."
            )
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
    with ExitStack() as stack:
        client = stack.enter_context(
            httpx.Client(
                base_url=args.base_url, timeout=180, trust_env=not args.agent_gold
            )
        )
        if password := os.getenv("GRAPH_BENCH_PASSWORD"):
            client.post(
                "/auth/login",
                json={
                    "username": os.getenv("GRAPH_BENCH_USERNAME", "admin"),
                    "password": password,
                },
            ).raise_for_status()
        document_hashes, seed_history = None, None
        if gold_manifest is not None:
            document_hashes, seeder = stack.enter_context(
                _qualification_answers(
                    client, args.collection_id, gold_manifest, args.split
                )
            )
            if args.seed_fixed_history:
                seed_history = seeder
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
                split=args.split,
                answer_runtimes=args.answer_runtime,
                answer_transports=args.answer_transport,
                agent_gold=gold_questions,
                document_hashes=document_hashes,
                seed_history=seed_history,
                continue_on_error=args.continue_on_error,
                profile=args.profile or args.label,
                repetition=args.repetition,
            )
        )
        if _get(client, "/agent-settings") != agent:
            raise RuntimeError(
                "The benchmark did not restore the original agent settings."
            )
    args.output.mkdir(parents=True, exist_ok=True)
    answer_rows = [
        {
            **{
                key: row[key]
                for key in (
                    "question_id",
                    "profile",
                    "repetition",
                    "family_id",
                    "split",
                    "category",
                    "primary_group",
                    "regime",
                    "requested_mode",
                    "expected_abstention",
                )
            },
            **evaluation,
        }
        for row in rows
        for evaluation in row["answer_evaluations"]
    ]
    report = {
        "configuration": {
            "label": args.label,
            "profile": args.profile or args.label,
            "repetition": args.repetition,
            "commit": args.commit or git_revision(),
            "corpus": dataset.corpus,
            "collection_id": str(args.collection_id) if args.collection_id else None,
            "ontology_regime": actual_regime,
            "active_ontology_id": active_id,
            "ontology_version": stats.get("ontology_version"),
            "regimes": list(dict.fromkeys(row["regime"] for row in rows)),
            "ontology_reference_sha256": hashlib.sha256(reference_source).hexdigest()
            if reference_source
            else None,
            "top_k": args.top_k,
            "split": args.split,
            "dataset_sha256": hashlib.sha256(source).hexdigest(),
            "agent_gold_sha256": hashlib.sha256(
                args.agent_gold.read_bytes()
            ).hexdigest()
            if args.agent_gold
            else None,
            "seed_fixed_history": args.seed_fixed_history,
            "continue_on_error": args.continue_on_error,
            "models": dict(args.model or []),
            "local_seeds": {},  # Synthetic PDFs and benchmark metrics are deterministic.
            "answer_runtimes": list(
                dict.fromkeys(
                    row["answer_requested_agent_type"] or row["answer_agent_type"]
                    for row in answer_rows
                )
            ),
            "answer_transports": list(
                dict.fromkeys(row["answer_transport"] for row in answer_rows)
            ),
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
        "summary": summarize(rows),
        "ontology_quality": quality,
    }
    (args.output / "results.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for name, records in (
        ("retrieval", rows),
        ("indexing", indexing),
        ("answers", answer_rows),
    ):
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
