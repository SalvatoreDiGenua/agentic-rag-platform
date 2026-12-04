# Il protocollo appaia letture equivalenti e distingue quelle a freddo da quelle che
# possono riutilizzare uno snapshot RDF già caricato.

"""Paired scoped RDF reads on a synthetic, isolated PostgreSQL/pgvector database.

Run from backend/ with GRAPH_CACHE_DATABASE_URL pointing to a disposable database:
    python -m benchmarks.graph_snapshot_cache --runs 24
"""

import argparse
import json
import os
import platform
from statistics import median
from time import perf_counter
from unittest.mock import patch
from uuid import UUID, uuid4

from rdflib import RDF, Graph
from sqlalchemy import case, create_engine, func, or_, select, text
from sqlalchemy.orm import Session

from app.database import initialize_db  # noqa: F401
from app.database.base import Base
from app.database.collection import CollectionModel
from app.database.document import DocumentModel
from app.database.knowledge_graph import DocumentKnowledgeGraphModel
from app.knowledge_graph import graph_retrieval as retrieval_module
from app.knowledge_graph import repository as graph_repository
from app.knowledge_graph.graph_retrieval import GraphRetrieval
from app.knowledge_graph.rdf import (
    KG,
    Entity,
    Evidence,
    Fact,
    Predicate,
    build_document_graph,
)
from app.knowledge_graph.repository import (
    GraphCorpus,
    GraphCorpusTooLarge,
    GraphRepository,
    GraphScopeUnavailable,
)
from app.models.document import (
    Document,
    DocumentChunk,
    DocumentPage,
    DocumentSourceSpan,
)
from app.repositories.document.postgres import PostgresDocumentRepository
from benchmarks.reporting import nearest_rank

QUESTION = "Which parts does Headlamp have?"
MAX_BYTES = 8 * 1024 * 1024
CORPUS_EVIDENCE = (
    f"PREFIX kg: <{KG}>\n"
    + """
    SELECT ?document ?page ?number ?chunk ?start ?end ?quote WHERE {
        ?assertion a kg:Relation ; kg:hasEvidence ?evidence .
        ?evidence kg:sourceDocument ?document ; kg:sourcePage ?page ;
            kg:sourceChunk ?chunk ; kg:startOffset ?start ; kg:endOffset ?end ;
            kg:quote ?quote .
        ?page kg:pageNumber ?number .
    }
"""
)


def create_fixture(engine, relations, documents):
    with Session(engine) as session:
        collection = CollectionModel(id=UUID(int=1), name="Synthetic RDF corpus")
        session.add(collection)
        session.commit()
        for document_index in range(documents):
            document = Document(
                id=UUID(int=document_index + 2),
                collection_id=collection.id,
                name=f"Fixture {document_index}.pdf",
                content=b"%PDF",
                uploaded_at=None,
            )
            page_id = UUID(int=100 + document_index)
            facts, chunks, quotes = [], [], []
            offset = 0
            for index in range(document_index, relations, documents):
                component = "Reflector" if index == 0 else f"Component {index}"
                vehicle = "Headlamp" if index == 0 else f"Vehicle {index}"
                quote = f"{component} is part of {vehicle}. Cité."
                span = DocumentSourceSpan(
                    page_id=page_id,
                    page_number=1,
                    start_offset=offset,
                    end_offset=offset + len(quote),
                    text=quote,
                )
                chunk = DocumentChunk(
                    id=UUID(int=1000 + index),
                    page_id=page_id,
                    chunk_index=len(chunks),
                    text=quote,
                    embedding=[1.0] + [0.0] * 767,
                    source_spans=[span],
                )
                facts.append(
                    (
                        Fact(Entity(component), Predicate.PART_OF, Entity(vehicle)),
                        Evidence(document.id, chunk.id, span),
                    )
                )
                chunks.append(chunk)
                quotes.append(quote)
                offset += len(quote) + 1
            page = DocumentPage(
                id=page_id,
                document_id=document.id,
                page_number=1,
                text="\n".join(quotes),
            )
            PostgresDocumentRepository(session).insert(document, [page], chunks)
            GraphRepository(session).replace(
                document.id, build_document_graph(document.id, facts)
            )
            session.commit()
        return collection.id


def read_baseline(repo, max_bytes):
    """Same two statements and byte checks as the original scoped loader."""
    version, ontology = repo.active_ontology()
    ontology_bytes = len(ontology.encode("utf-8")) if ontology else 0
    if ontology_bytes > max_bytes:
        raise GraphCorpusTooLarge
    model = DocumentKnowledgeGraphModel
    missing = repo.session.scalar(
        select(DocumentModel.id)
        .outerjoin(model, model.document_id == DocumentModel.id)
        .where(
            DocumentModel.collection_id == repo.collection_id,
            or_(model.document_id.is_(None), model.ontology_version != version),
        )
        .limit(1)
    )
    if missing is not None:
        raise GraphScopeUnavailable("graph_incompatible")
    corpus_size = func.sum(func.octet_length(model.asserted_turtle)).over()
    statement = (
        select(case((corpus_size <= max_bytes - ontology_bytes, model.asserted_turtle)))
        .join(DocumentModel)
        .where(
            model.ontology_version == version,
            DocumentModel.collection_id == repo.collection_id,
        )
    )
    return repo.session.scalars(statement).all(), ontology, version


def measure(engine, collection_id, mode):
    sample = {}
    graphs, evidence = [], []
    orig_load = GraphRepository.load_corpus_with_coverage
    orig_read = GraphRepository._read_corpus
    orig_ontology = GraphRepository.active_ontology
    orig_search = retrieval_module.search_evidence

    def time_read(call, *args, **kwargs):
        started = perf_counter()
        value = call(*args, **kwargs)
        sample["sql"] = sample.get("sql", 0) + (perf_counter() - started)
        return value

    def load(repo, *, max_bytes, **kwargs):
        started = perf_counter()
        if mode == "baseline":
            sources, ontology, version = time_read(read_baseline, repo, max_bytes)
            graph = Graph(store="Oxigraph")
            for turtle in sources:
                if turtle is None:
                    raise GraphCorpusTooLarge
                graph.parse(data=turtle, format="turtle")
            if graph and ontology:
                graph.parse(data=ontology, format="turtle")
            # The historical control did not compute evidence coverage.
            corpus = GraphCorpus(graph, len(sources), 0, len(sources), version)
        else:
            with (
                patch.object(
                    GraphRepository,
                    "active_ontology",
                    lambda repo: time_read(orig_ontology, repo),
                ),
                patch.object(
                    GraphRepository,
                    "_read_corpus",
                    lambda *args, **kwargs: time_read(orig_read, *args, **kwargs),
                ),
            ):
                corpus = orig_load(repo, max_bytes=max_bytes, **kwargs)
        sample["snapshot"] = perf_counter() - started - sample["sql"]
        graphs.append(corpus.graph)
        return corpus

    def search(*args, **kwargs):
        started = perf_counter()
        hits = orig_search(*args, **kwargs)
        sample["evidence_search"] = perf_counter() - started
        evidence.extend(hits)
        return hits

    if mode == "cold":
        graph_repository._SCOPED_CORPUS_CACHE = graph_repository._ScopedCorpusCache()
    with (
        patch.object(GraphRepository, "load_corpus_with_coverage", load),
        patch.object(retrieval_module, "search_evidence", search),
    ):
        started = perf_counter()
        chunks, status = GraphRetrieval(
            engine,
            max_bytes=MAX_BYTES,
            hops=2,
            collection_id=collection_id,
            scoped=True,
        ).retrieve(QUESTION, top_k=10)
        sample["retrieval"] = perf_counter() - started

    graph = graphs[0]
    assertions = {
        (subject, predicate, obj)
        for owner, subject in graph.subject_objects(RDF.subject)
        for predicate in graph.objects(owner, RDF.predicate)
        for obj in graph.objects(owner, RDF.object)
    }
    sources = {
        (
            hit.document_id,
            hit.span.page_id,
            hit.span.page_number,
            hit.chunk_id,
            hit.span.start_offset,
            hit.span.end_offset,
            hit.span.text,
        )
        for hit in evidence
    }
    delivered = {
        (
            chunk.document_id,
            chunk.chunk_id,
            span.page_id,
            span.page_number,
            span.start_offset,
            span.end_offset,
            span.text,
        )
        for chunk in chunks
        for span in chunk.source_spans
    }
    assert status is None
    assert delivered and sources
    corpus_evidence = {tuple(row) for row in graph.query(CORPUS_EVIDENCE)}
    return sample, (assertions, sources, delivered, corpus_evidence), graph


def summarize(samples):
    timings = {}
    for metric in samples[0]:
        values = [sample[metric] for sample in samples]
        timings[metric] = {
            "median_ms": round(median(values) * 1000, 3),
            "p95_ms": round(nearest_rank(values) * 1000, 3),
        }
    return timings


def run(admin, database_url, relations, documents, runs, baseline_only):
    schema = f"graph_cache_benchmark_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(
        database_url,
        connect_args={"options": f"-csearch_path={schema},public"},
        execution_options={"schema_translate_map": {None: schema}},
    )
    try:
        Base.metadata.create_all(engine)
        collection_id = create_fixture(engine, relations, documents)
        modes = ["baseline"] if baseline_only else ["baseline", "cold", "warm"]
        samples = {mode: [] for mode in modes}
        # La lettura di riferimento fissa fatti e prove attesi prima delle misure, per
        # verificare l'equivalenza durante ogni esecuzione.
        _, expected, _ = measure(engine, collection_id, "baseline")
        assert len(expected[0]) == relations
        assert len(expected[3]) == relations
        last_cold_graph = None
        if not baseline_only:
            _, cold_output, last_cold_graph = measure(engine, collection_id, "cold")
            _, warm_output, warm_graph = measure(engine, collection_id, "warm")
            assert cold_output == warm_output == expected
            assert warm_graph is last_cold_graph
        for index in range(runs):
            # Balance order, keeping the previous sample's snapshot available to warm runs.
            shift = index % len(modes)
            for mode in modes[shift:] + modes[:shift]:
                sample, output, graph = measure(engine, collection_id, mode)
                assert output == expected
                if mode == "cold":
                    assert graph is not last_cold_graph
                    last_cold_graph = graph
                elif mode == "warm":
                    assert graph is last_cold_graph
                samples[mode].append(sample)
        return {
            "relations": relations,
            "documents": documents,
            "assertions_equal": len(expected[0]),
            "corpus_evidence_tuples_equal": len(expected[3]),
            "question_evidence_tuples_equal": len(expected[1]),
            "question_delivered_tuples_equal": len(expected[2]),
            "timings": {mode: summarize(values) for mode, values in samples.items()},
        }
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=24)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    if args.runs < 20:
        parser.error("--runs must be at least 20")
    database_url = os.environ.get("GRAPH_CACHE_DATABASE_URL")
    if not database_url:
        parser.error("set GRAPH_CACHE_DATABASE_URL to an isolated PostgreSQL database")
    admin = create_engine(database_url)
    try:
        with admin.begin() as connection:
            connection.execute(
                text("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
            )
            pg_version = connection.scalar(text("SHOW server_version"))
        print(
            json.dumps(
                {
                    "platform": platform.platform(),
                    "processor": platform.processor(),
                    "python": platform.python_version(),
                    "postgresql": pg_version,
                    "runs_per_mode": args.runs,
                    "warmup_in_samples": False,
                    "fixtures": [
                        run(
                            admin,
                            database_url,
                            relations,
                            documents,
                            args.runs,
                            args.baseline_only,
                        )
                        for relations, documents in ((150, 5), (1500, 15))
                    ],
                },
                indent=2,
            ),
            flush=True,
        )
    finally:
        admin.dispose()


if __name__ == "__main__":
    main()
