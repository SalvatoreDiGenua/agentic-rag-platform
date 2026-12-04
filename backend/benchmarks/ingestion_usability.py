# Il corpus AI Act percorre l'ammissione HTTP e l'indicizzazione in background.
# L'accettazione del file è misurata separatamente dalla disponibilità per la ricerca.

"""Exercise real upload -> background vectors on the supplied AI Act corpus.

Run with ``python -m benchmarks.ingestion_usability --database-url ...``.
Only a database named usability_* is accepted. No tables are dropped and no
application credentials or document text are written to the report.
"""

import argparse
import json
import math
import os
import time
from pathlib import Path
from uuid import UUID, uuid4


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--corpus", type=Path, default=Path("data/ai_act"))
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("../docs/audits/2026-11-12-corpus-ingestion.json"),
    )
    parser.add_argument("--timeout", type=int, default=1500)
    args = parser.parse_args()

    from sqlalchemy.engine import make_url

    target = make_url(args.database_url)
    if not target.database or not target.database.startswith("usability_"):
        raise SystemExit("Use an explicitly isolated usability_* test database.")
    for name, value in {
        "POSTGRES_HOST": target.host,
        "POSTGRES_PORT": target.port or 5432,
        "POSTGRES_DB": target.database,
        "POSTGRES_USER": target.username,
        "POSTGRES_PASSWORD": target.password,
        "GRAPH_AUTO_INDEX": "false",
        "INGESTION_MAX_RUNNING": "1",
    }.items():
        os.environ[name] = str(value)

    from fastapi.testclient import TestClient
    from pypdf import PdfReader
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.database.document import (
        DocumentChunkModel,
        DocumentModel,
        DocumentPageModel,
    )
    from app.database.ingestion import DocumentIngestionJob
    from app.database.initialize_db import create_tables
    from app.dependencies.auth import require_user
    from app.dependencies.database import get_engine
    from app.main import app

    create_tables()
    paths = sorted(args.corpus.glob("*.pdf"))
    if not paths:
        raise SystemExit("No corpus PDFs found.")
    files = [("files", (p.name, p.read_bytes(), "application/pdf")) for p in paths]
    keys = [str(uuid4()) for _ in files]
    report = {
        "real_embeddings": True,
        "graph_auto_index": False,
        "database": target.database,
        "documents": [],
    }
    app.dependency_overrides[require_user] = lambda: "isolated-corpus-verification"
    started = time.perf_counter()
    try:
        with TestClient(app) as client:
            created = client.post(
                "/collections",
                json={
                    "name": "AI Act corpus verification " + uuid4().hex[:8],
                    "description": "European AI Act regulations and guidance, isolated verification corpus.",
                    "keywords": ["AI Act", "intelligenza artificiale", "GPAI"],
                },
            )
            created.raise_for_status()
            collection_id = created.json()["id"]
            report["collection_id"] = collection_id
            accepted_at = time.perf_counter()
            response = client.post(
                "/ingestion/jobs",
                params={"collection_id": collection_id},
                data={"idempotency_keys": keys},
                files=files,
            )
            response.raise_for_status()
            assert response.status_code == 202
            items = response.json()["items"]
            assert len(items) == len(paths) and all(i["job"] for i in items), items
            jobs = {i["job"]["id"]: i["job"] for i in items}
            report["acceptance_seconds"] = round(time.perf_counter() - accepted_at, 3)
            print(
                json.dumps(
                    {"accepted": len(jobs), "seconds": report["acceptance_seconds"]}
                ),
                flush=True,
            )
            deadline = time.monotonic() + args.timeout
            last = {}
            while any(
                job["status"] in ("pending", "processing") for job in jobs.values()
            ):
                if time.monotonic() > deadline:
                    raise TimeoutError(
                        "Corpus jobs did not complete within the verification deadline."
                    )
                for job_id in jobs:
                    status = client.get("/ingestion/jobs/" + job_id)
                    status.raise_for_status()
                    job = jobs[job_id] = status.json()
                    total = job["total_units"]
                    bucket = int(10 * job["completed_units"] / total) if total else 0
                    marker = (job["status"], job["stage"], bucket)
                    if marker != last.get(job_id):
                        print(
                            json.dumps(
                                {
                                    "file": job["filename"],
                                    "status": job["status"],
                                    "stage": job["stage"],
                                    "completed": job["completed_units"],
                                    "total": total,
                                }
                            ),
                            flush=True,
                        )
                        last[job_id] = marker
                time.sleep(0.5)
            assert all(j["status"] == "ready" for j in jobs.values()), jobs

            # A repeated acknowledgement request must not create another job/document.
            repeated = client.post(
                "/ingestion/jobs",
                params={"collection_id": collection_id},
                data={"idempotency_keys": keys},
                files=files,
            )
            repeated.raise_for_status()
            assert {i["job"]["id"] for i in repeated.json()["items"]} == set(jobs)
            docs = client.get(f"/collections/{collection_id}/documents")
            docs.raise_for_status()
            assert len(docs.json()) == len(paths)
            by_name = {p.name: p for p in paths}
            with Session(get_engine()) as session:
                for job in jobs.values():
                    doc_id = UUID(job["document_id"])
                    assert str(doc_id) == job["id"]
                    document = session.get(DocumentModel, doc_id)
                    assert document and str(document.collection_id) == collection_id
                    row = session.get(DocumentIngestionJob, UUID(job["id"]))
                    assert row.source is None
                    pages = {
                        p.id: p
                        for p in session.scalars(
                            select(DocumentPageModel).where(
                                DocumentPageModel.document_id == doc_id
                            )
                        )
                    }
                    chunks = list(
                        session.scalars(
                            select(DocumentChunkModel).where(
                                DocumentChunkModel.page_id.in_(pages)
                            )
                        )
                    )
                    leaves = [c for c in chunks if c.embedding is not None]
                    assert leaves
                    for chunk in chunks:
                        for span in chunk.source_spans:
                            page = pages[UUID(span["page_id"])]
                            assert span["page_number"] == page.page_number
                            assert (
                                span["text"]
                                == page.text[span["start_offset"] : span["end_offset"]]
                            )
                    for leaf in leaves:
                        assert len(leaf.embedding) == 768 and all(
                            math.isfinite(float(v)) for v in leaf.embedding
                        )
                    report["documents"].append(
                        {
                            "filename": document.name,
                            "document_id": str(doc_id),
                            "physical_pages": len(
                                PdfReader(by_name[document.name]).pages
                            ),
                            "indexed_pages": len(pages),
                            "chunks": len(chunks),
                            "vector_leaves": len(leaves),
                            "status": job["status"],
                            "attempts": job["attempts"],
                            "source_bytes_cleared": True,
                            "exact_spans_checked": True,
                        }
                    )
            report["idempotent_resubmission"] = True
            report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
    finally:
        app.dependency_overrides.pop(require_user, None)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "complete": len(report["documents"]),
                "elapsed_seconds": report["elapsed_seconds"],
                "report": str(args.report),
            }
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
