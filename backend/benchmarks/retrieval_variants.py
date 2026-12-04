# Il disegno del benchmark confronta ricerca lessicale e posizione del reranking sia
# alla profondità nativa sia alla stessa profondità per tutte le varianti.

"""Compare scoped hybrid retrieval arms without changing application settings."""

import argparse
import hashlib
import json
from collections.abc import Callable
from contextlib import AbstractContextManager, contextmanager
from itertools import product
from pathlib import Path
from statistics import mean
from time import perf_counter
from uuid import UUID

from sqlalchemy import Engine, Select, func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import initialize_db  # noqa: F401
from app.database.collection import CollectionModel
from app.database.document import DocumentChunkModel, DocumentModel, DocumentPageModel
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
from app.services.retrieval import (
    RERANK_CANDIDATE_FACTOR,
    RetrievalOptions,
    RetrievalService,
)

from .dataset import Dataset, Question
from .graph_rag import (
    _chunks_to_references,
    reciprocal_rank,
    retrieval_metrics,
    summarize,
)
from .reporting import git_revision, nearest_rank

ARMS = {
    "baseline": (False, False),
    "A": (False, True),
    "B": (True, False),
    "C": (True, True),
}


def summarize_ann(rows: list[dict], top_k: int) -> dict:
    def metrics(pairs: list[dict]) -> dict:
        recall = [
            len(set(row["ann_ids"]).intersection(row["exact_ids"]))
            / len(row["exact_ids"])
            for row in pairs
            if row["exact_ids"]
        ]
        eligible = [row for row in pairs if len(row["exact_ids"]) == top_k]
        underfilled = sum(len(row["ann_ids"]) < top_k for row in eligible)
        return {
            "queries": len(pairs),
            "ann_recall": mean(recall) if recall else None,
            "recall_eligible_queries": len(recall),
            "underfill_eligible_queries": len(eligible),
            "underfilled_queries": underfilled,
            "underfill_rate": underfilled / len(eligible) if eligible else None,
            "ann_p95_ms": nearest_rank(row["ann_latency_ms"] for row in pairs),
            "exact_p95_ms": nearest_rank(row["exact_latency_ms"] for row in pairs),
            "exact_boundary_ties": sum(row["exact_boundary_tie"] for row in pairs),
        }

    return {
        "overall": metrics(rows),
        "by_selectivity": {
            band: metrics([row for row in rows if row["selectivity_band"] == band])
            for band in ("<1%", "1%-10%", ">10%")
        },
        "by_comparison": {
            comparison: metrics(
                [row for row in rows if row["comparison"] == comparison]
            )
            for comparison in ("ann/exact", "exact/exact")
        },
    }


def _hnsw_plan(session: Session, statement: Select) -> bool:
    connection = session.connection()
    sql = statement.compile(
        dialect=connection.dialect, compile_kwargs={"literal_binds": True}
    )
    explanation = connection.exec_driver_sql(
        f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}"
    ).scalar_one()

    def uses_hnsw(node: dict) -> bool:
        return node.get("Index Name") == "ix_document_chunks_embedding_hnsw" or any(
            uses_hnsw(child) for child in node.get("Plans", ())
        )

    return uses_hnsw(explanation[0]["Plan"])


def compare_ann(
    dataset: Dataset,
    engine: Engine,
    collection_id: UUID,
    embedding_model: str,
    embed: Callable[[str], list[float]],
    *,
    top_k: int,
    passes: int,
) -> dict:
    options = RetrievalOptions(top_k=top_k)
    queries = [(question, embed(question.query)) for question in dataset.questions]
    compatible_leaves = (
        select(
            func.count().filter(DocumentModel.collection_id == collection_id),
            func.count(),
        )
        .select_from(DocumentChunkModel)
        .join(DocumentPageModel, DocumentChunkModel.page_id == DocumentPageModel.id)
        .join(DocumentModel, DocumentPageModel.document_id == DocumentModel.id)
        .where(
            DocumentChunkModel.embedding.is_not(None),
            DocumentModel.embedding_model == embedding_model,
        )
    )
    rows = []
    for pass_number in range(1, passes + 1):
        for question, embedding in queries:
            with Session(engine) as session:
                session.execute(
                    text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                )
                # Replan each execution so an earlier prepared plan cannot mask the
                # index-scan setting for the current arm.
                session.execute(text("SET LOCAL plan_cache_mode = force_custom_plan"))
                repository = PostgresDocumentRepository(
                    session,
                    collection_id=collection_id,
                    scoped=True,
                    embedding_model=embedding_model,
                )
                repository.configure_vector_search()
                statement = repository.vector_candidates(
                    embedding, options.top_k, options.score_threshold
                )
                indexscan = session.execute(text("SHOW enable_indexscan")).scalar_one()
                started = perf_counter()
                ann = session.execute(statement).all()
                ann_ms = (perf_counter() - started) * 1000

                session.execute(text("SET LOCAL enable_indexscan = off"))
                started = perf_counter()
                session.execute(statement).all()
                exact_ms = (perf_counter() - started) * 1000

                # The separate diagnostic yields a deterministic control and detects a
                # tie on the far side of the cutoff without changing either timed query.
                exact_ordered = session.execute(
                    statement.order_by(DocumentChunkModel.id).limit(top_k + 1)
                ).all()
                tied = (
                    len(exact_ordered) > top_k
                    and exact_ordered[top_k - 1][1] == exact_ordered[top_k][1]
                )
                if _hnsw_plan(session, statement):
                    raise RuntimeError("The exact-control plan used the HNSW index.")
                if indexscan == "on":
                    session.execute(text("SET LOCAL enable_indexscan = on"))
                approximate = _hnsw_plan(session, statement)
                scoped_leaves, total_leaves = session.execute(compatible_leaves).one()
            fraction = scoped_leaves / total_leaves if total_leaves else 0.0
            rows.append(
                {
                    "question_id": question.id,
                    "pass": pass_number,
                    "comparison": "ann/exact" if approximate else "exact/exact",
                    "compatible_collection_leaves": scoped_leaves,
                    "compatible_total_leaves": total_leaves,
                    "selectivity": fraction,
                    "selectivity_band": (
                        "<1%"
                        if fraction < 0.01
                        else "1%-10%"
                        if fraction <= 0.10
                        else ">10%"
                    ),
                    "ann_ids": [str(chunk_id) for chunk_id, _ in ann],
                    "exact_ids": [
                        str(chunk_id) for chunk_id, _ in exact_ordered[:top_k]
                    ],
                    "exact_boundary_tie": tied,
                    "ann_latency_ms": ann_ms,
                    "exact_latency_ms": exact_ms,
                }
            )
    return {
        "score_threshold": options.score_threshold,
        "summary": summarize_ann(rows, top_k),
        "rows": rows,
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
            coverage = (
                service.graph_coverage(mode=RetrievalMode.HYBRID)
                if isinstance(service, RetrievalService)
                else None
            )
        return outcome, elapsed, coverage

    # Si registra separatamente il primo avvio, poi si preriscaldano tutte le
    # combinazioni prima di cronometrare i passaggi.
    cold, cold_ms, cold_coverage = retrieve(dataset.questions[0], "native", "baseline")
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
                outcome, latency, coverage = retrieve(question, schedule, arm)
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
                        "graph_coverage": coverage,
                        "graph_query_status": outcome.graph_query_status,
                        "graph_result_count": outcome.graph_result_count,
                        "graph_entity_ids": list(outcome.matched_entity_ids or ()),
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
        samples = [row for row in rows if row["regime"] == regime]
        statistics["overall"]["retrieval_latency_p95_ms"] = nearest_rank(
            [row["retrieval_latency_ms"] for row in samples]
        )
        statistics["overall"]["graph_fallback_rate"] = mean(
            row["graph_result_count"] == 0 for row in samples
        )
    return {
        "top_k": top_k,
        "rerank": rerank,
        "passes": passes,
        "uniform_candidate_depth": uniform_depth,
        "cold_start": {
            "regime": "native/baseline",
            "question_id": dataset.questions[0].id,
            "retrieval_latency_ms": cold_ms,
            "graph_status": cold.graph_status,
            "graph_coverage": cold_coverage,
            "graph_result_count": cold.graph_result_count,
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
    parser.add_argument("--compare-ann", action="store_true")
    parser.add_argument(
        "--graph-scenario",
        choices=("baseline", "ontology-change", "upload", "deletion"),
        default="baseline",
    )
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
    if args.compare_ann:
        report["ann_comparison"] = compare_ann(
            dataset,
            engine,
            args.collection_id,
            settings.embedding_model,
            get_embedding_service().embed,
            top_k=args.top_k,
            passes=args.passes,
        )
    if active_ontology() != ontology_id:
        raise RuntimeError("The active ontology changed during the benchmark.")
    report.update(
        {
            "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(),
            "collection_id": str(args.collection_id),
            "active_ontology_id": str(ontology_id) if ontology_id else None,
            "graph_ontology_version": str(ontology_id)
            if ontology_id
            else ONTOLOGY_VERSION,
            "graph_hybrid_allow_partial": settings.graph_hybrid_allow_partial,
            "graph_scenario": args.graph_scenario,
            "commit": git_revision(),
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
