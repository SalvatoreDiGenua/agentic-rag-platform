# Il disegno del benchmark confronta ricerca lessicale e posizione del reranking sia
# alla profondità nativa sia alla stessa profondità per tutte le varianti.

"""Compare scoped hybrid retrieval arms without changing application settings."""

import argparse
import hashlib
import json
from collections.abc import Callable
from contextlib import AbstractContextManager, contextmanager
from itertools import product
from math import ceil
from pathlib import Path
from time import perf_counter
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.collection import CollectionModel
from app.dependencies.database import get_engine
from app.dependencies.reranker import get_reranker_service
from app.dependencies.retrieval import (
    get_retrieval_service,
    get_scoped_document_repository,
)
from app.knowledge_graph.rdf import ONTOLOGY_VERSION
from app.models.retrieval import RetrievalMode
from app.repositories.document.postgres import PostgresDocumentRepository
from app.services.embedding import get_embedding_service
from app.services.retrieval import RERANK_CANDIDATE_FACTOR, RetrievalService

from .graph_rag import (
    Dataset,
    Question,
    _chunks_to_references,
    _commit,
    reciprocal_rank,
    retrieval_metrics,
    summarize,
)

ARMS = {
    "baseline": (False, False),
    "A": (False, True),
    "B": (True, False),
    "C": (True, True),
}


def run(
    dataset: Dataset,
    service_factory: Callable[[], AbstractContextManager[RetrievalService]],
    *,
    top_k: int = 10,
    rerank: bool = True,
    passes: int = 3,
) -> dict:
    if not 1 <= top_k <= 50 or passes < 1:
        raise ValueError("Use top_k from 1 to 50 and at least one measured pass.")
    uniform_depth = top_k * RERANK_CANDIDATE_FACTOR
    schedules = list(product(("native", "uniform"), ARMS))

    def retrieve(question: Question, schedule: str, arm: str):
        lexical, rerank_after_fusion = ARMS[arm]
        with service_factory() as service:
            start = perf_counter()
            outcome = service.retrieve_mode(
                question.query,
                RetrievalMode.HYBRID,
                top_k=top_k,
                rerank=rerank,
                lexical=lexical,
                rerank_after_fusion=rerank_after_fusion,
                candidate_k=uniform_depth if schedule == "uniform" else None,
            )
            elapsed = (perf_counter() - start) * 1000
        return outcome, elapsed

    # Si registra separatamente il primo avvio, poi si preriscaldano tutte le
    # combinazioni prima di cronometrare i passaggi.
    _, cold_ms = retrieve(dataset.questions[0], "native", "baseline")
    for question in dataset.questions:
        for schedule, arm in schedules:
            retrieve(question, schedule, arm)

    rows = []
    for run_index in range(passes):
        for question_index, question in enumerate(dataset.questions):
            # La rotazione impedisce che una variante venga sempre eseguita per prima
            # sulla stessa domanda.
            start = (run_index + question_index) % len(schedules)
            for schedule, arm in schedules[start:] + schedules[:start]:
                outcome, latency = retrieve(question, schedule, arm)
                hits = _chunks_to_references(
                    [chunk.model_dump() for chunk in outcome.chunks]
                )
                expected = [] if question.expected_abstention else question.evidence
                precision, recall = retrieval_metrics(hits, expected, top_k)
                rows.append(
                    {
                        "regime": f"{schedule}/{arm}",
                        "pass": run_index + 1,
                        "question_id": question.id,
                        "family_id": question.family_id or question.id,
                        "split": question.split,
                        "category": question.category,
                        "primary_group": question.primary_group,
                        "expected_abstention": question.expected_abstention,
                        "prior_user_turn_count": len(question.prior_user_turns),
                        "requested_mode": RetrievalMode.HYBRID.value,
                        "effective_mode": outcome.effective_mode.value,
                        "graph_status": outcome.graph_status,
                        "evidence_mode": outcome.evidence_mode,
                        "precision_at_k": precision,
                        "recall_at_k": recall,
                        "reciprocal_rank": reciprocal_rank(hits, expected),
                        "retrieval_latency_ms": latency,
                        "expected_evidence_count": len(expected),
                        "evidence_count": len(outcome.chunks),
                        "retrieved_chunk_ids": [
                            str(chunk.chunk_id) for chunk in outcome.chunks
                        ],
                        "experimental_channels": {
                            str(chunk_id): channels
                            for chunk_id, channels in (
                                outcome.experimental_channels or outcome.channels
                            ).items()
                        },
                        "verified_graph_paths": [
                            [
                                {
                                    "assertion_id": premise.assertion_id,
                                    "sources": [
                                        {
                                            "document_id": str(hit.document_id),
                                            "chunk_id": str(hit.chunk_id),
                                            "page_id": str(hit.span.page_id),
                                            "page_number": hit.span.page_number,
                                            "start_offset": hit.span.start_offset,
                                            "end_offset": hit.span.end_offset,
                                        }
                                        for hit in premise.evidence
                                    ],
                                }
                                for premise in path.premises
                            ]
                            for path in outcome.graph_paths
                        ],
                    }
                )

    summary = summarize(rows)
    for regime, statistics in summary["by_regime"].items():
        latencies = sorted(
            row["retrieval_latency_ms"] for row in rows if row["regime"] == regime
        )
        statistics["overall"]["retrieval_latency_p95_ms"] = latencies[
            ceil(0.95 * len(latencies)) - 1
        ]
    return {
        "top_k": top_k,
        "rerank": rerank,
        "passes": passes,
        "uniform_candidate_depth": uniform_depth,
        "cold_start": {
            "regime": "native/baseline",
            "question_id": dataset.questions[0].id,
            "retrieval_latency_ms": cold_ms,
        },
        "summary": summary,
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--collection-id", required=True, type=UUID)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--passes", type=int, default=3)
    parser.add_argument("--no-rerank", action="store_true")
    args = parser.parse_args()
    dataset_bytes = args.dataset.read_bytes()
    dataset = Dataset.model_validate_json(dataset_bytes)
    settings = get_settings()
    engine = get_engine()

    def active_ontology():
        with Session(engine) as session:
            collection = session.get(CollectionModel, args.collection_id)
            if collection is None:
                raise ValueError("The benchmark collection does not exist.")
            return collection.active_ontology_id

    @contextmanager
    def scoped_service():
        with Session(engine) as session:
            repository = get_scoped_document_repository(
                args.collection_id,
                session,
                PostgresDocumentRepository(
                    session, embedding_model=settings.embedding_model
                ),
            )
            yield get_retrieval_service(
                repository,
                engine,
                settings,
                get_embedding_service,
                get_reranker_service,
                args.collection_id,
            )

    ontology_id = active_ontology()
    report = run(
        dataset,
        scoped_service,
        top_k=args.top_k,
        rerank=not args.no_rerank,
        passes=args.passes,
    )
    if active_ontology() != ontology_id:
        raise RuntimeError("The active ontology changed during the benchmark.")
    report.update(
        {
            "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(),
            "collection_id": str(args.collection_id),
            "active_ontology_id": str(ontology_id) if ontology_id else None,
            "graph_ontology_version": ONTOLOGY_VERSION,
            "commit": _commit(),
            "embedding_model": settings.embedding_model,
            "reranker_model": settings.reranker_model if not args.no_rerank else None,
            "graph_hops": settings.graph_retrieval_hops,
            "graph_max_bytes": settings.graph_retrieval_max_bytes,
            "graph_verify_paths": settings.graph_verify_paths,
            "seed": None,
        }
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
