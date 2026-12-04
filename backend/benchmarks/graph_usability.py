# Le prove deterministiche esercitano i checkpoint sui documenti persistiti. Un campione
# limitato a parte misura le chiamate effettive di estrazione.

"""Deterministic checkpoint mechanics on persisted corpus; separate bounded live sample.

No vector/document mutations, resets, or partial RDF snapshots. The deterministic
provider returns empty validated candidates and proves mechanics, not semantics.
"""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import UUID

from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--collection-id", type=UUID, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--live-calls", type=int, default=3)
    args = parser.parse_args()
    target = make_url(args.database_url)
    if (
        target.database != "usability_test"
        or target.host not in {"127.0.0.1", "host.docker.internal"}
        or target.port != 55434
    ):
        raise SystemExit(
            "Only the isolated usability_test database on port55434 is allowed."
        )
    if not 0 <= args.live_calls <= 20:
        raise SystemExit("Live calls must be between 0 and20.")
    for name, value in {
        "POSTGRES_HOST": target.host,
        "POSTGRES_PORT": target.port,
        "POSTGRES_DB": target.database,
        "POSTGRES_USER": target.username,
        "POSTGRES_PASSWORD": target.password,
    }.items():
        os.environ[name] = str(value)

    from app.api.knowledge_graph import graph_index_status
    from app.database import initialize_db  # noqa: F401
    from app.database.document import (
        DocumentChunkModel,
        DocumentModel,
        DocumentPageModel,
    )
    from app.database.graph_checkpoint import DocumentGraphWorkModel
    from app.database.knowledge_graph import DocumentKnowledgeGraphModel
    from app.knowledge_graph.checkpoints import GraphContinuation
    from app.knowledge_graph.extraction import KnowledgeExtractor
    from app.knowledge_graph.indexing import (
        _make_extractor,
        _resolve_scope,
        index_document,
    )
    from app.models.document import DocumentChunk, DocumentPage

    engine = create_engine(args.database_url)
    report = {
        "database": target.database,
        "collection_id": str(args.collection_id),
        "deterministic_provider": "empty schema-valid candidates; no semantic accuracy claim",
        "documents": [],
        "live": [],
    }
    with Session(engine) as session:
        documents = session.execute(
            select(DocumentModel.id, DocumentModel.name)
            .where(DocumentModel.collection_id == args.collection_id)
            .order_by(DocumentModel.name)
        ).all()
        if len(documents) != 8:
            raise SystemExit("Expected exactly the eight verified corpus documents.")
        if (
            session.scalar(
                select(DocumentKnowledgeGraphModel.document_id)
                .join(DocumentModel)
                .where(DocumentModel.collection_id == args.collection_id)
                .limit(1)
            )
            is not None
        ):
            raise SystemExit(
                "Corpus already has graph snapshots; refusing to replace benchmark results."
            )

    calls = 0

    class DeterministicProvider:
        def invoke(self, messages):
            nonlocal calls
            calls += 1
            return {"entities": [], "relations": []}

    extractor = KnowledgeExtractor(DeterministicProvider(), slice_seconds=10)
    started = perf_counter()
    for identifier, name in documents:
        before = calls
        slices = 0
        began = perf_counter()
        while True:
            slices += 1
            with patch(
                "app.knowledge_graph.extraction.monotonic",
                side_effect=lambda: calls * 10 / 64,
            ):
                try:
                    index_document(
                        engine,
                        extractor,
                        identifier,
                        expected_collection_id=args.collection_id,
                    )
                except GraphContinuation:
                    with Session(engine) as session:
                        assert (
                            session.get(DocumentKnowledgeGraphModel, identifier) is None
                        )
                    continue
            break
        with Session(engine) as session:
            status = graph_index_status(identifier, session, args.collection_id)
            work = session.get(DocumentGraphWorkModel, identifier)
            assert (
                status.status == "ready"
                and status.completed_chunks == status.total_chunks
            )
            assert calls - before == status.total_chunks and work.failure_count == 0
        row = {
            "document_id": str(identifier),
            "filename": name,
            "chunks": calls - before,
            "slices": slices,
            "elapsed_seconds": round(perf_counter() - began, 3),
            "status": status.status,
            "failures": work.failure_count,
        }
        report["documents"].append(row)
        args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(row), flush=True)
    report["deterministic_seconds"] = round(perf_counter() - started, 3)
    report["deterministic_provider_calls"] = calls
    report["total_slices"] = sum(row["slices"] for row in report["documents"])

    # Separate in-memory sample: real persisted spans, no snapshot/cache mutation.
    if args.live_calls:
        base = _make_extractor()
        base.model = base.model.model_copy(update={"max_retries": 0})
        for identifier, name in documents[: args.live_calls]:
            with Session(engine) as session:
                scope = _resolve_scope(session, identifier)
                stored = session.scalar(
                    select(DocumentChunkModel)
                    .join(DocumentPageModel)
                    .where(
                        DocumentPageModel.document_id == identifier,
                        DocumentChunkModel.embedding.is_not(None),
                    )
                    .order_by(
                        DocumentPageModel.page_number, DocumentChunkModel.chunk_index
                    )
                    .limit(1)
                )
                page = DocumentPage.model_validate(
                    session.get(DocumentPageModel, stored.page_id), from_attributes=True
                )
                chunk = DocumentChunk.model_validate(stored, from_attributes=True)
            run = base.for_collection(scope.collection_id, scope.vocabulary)
            cache = {}
            run.checkpoints = cache
            run.on_validated = lambda chunk_id, payload, usage, cache=cache: (
                cache.update({chunk_id: payload})
            )
            began = perf_counter()
            row = {
                "document_id": str(identifier),
                "filename": name,
                "provider_calls": 1,
            }
            try:
                graph = run.extract(identifier, [page], [chunk])
                usage = run.token_usage
                assert chunk.id in cache

                # A cached replay uses a provider that would fail if dispatched.
                class ForbiddenReplay:
                    def invoke(self, _messages):
                        raise AssertionError("Cached live chunk was replayed")

                run.extractor = ForbiddenReplay()
                assert len(run.extract(identifier, [page], [chunk])) == len(graph)
                row.update(
                    status="validated_and_resumed",
                    triples=len(graph),
                    token_usage=usage,
                )
            except Exception as error:  # noqa: BLE001 - report safe bounded sample outcomes
                row.update(status="failed", safe_error=type(error).__name__)
            row["elapsed_seconds"] = round(perf_counter() - began, 3)
            report["live"].append(row)
            args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(json.dumps(row), flush=True)
    args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
