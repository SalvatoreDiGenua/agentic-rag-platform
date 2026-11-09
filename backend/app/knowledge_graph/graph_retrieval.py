"""Bounded SPARQL traversal over document-backed RDF assertions."""

import logging
import re
from dataclasses import dataclass
from uuid import UUID

from rdflib import RDF, RDFS, Graph
from rdflib.plugins.sparql import prepareQuery
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..models.document import (
    DocumentRetrievedChunk,
    DocumentRetrievedChunks,
    DocumentSourceSpan,
)
from ..repositories.document.postgres import PostgresDocumentRepository
from .rdf import KG, infer, normalize_name
from .repository import GraphCorpusTooLarge, GraphRepository

logger = logging.getLogger(__name__)

_ADJACENT = prepareQuery(
    """
    SELECT ?fact ?s ?p ?o ?neighbor WHERE {
        ?fact a kg:Relation ; rdf:subject ?s ; rdf:predicate ?p ; rdf:object ?o .
        { ?fact rdf:subject ?seed ; rdf:object ?neighbor }
        UNION
        { ?fact rdf:object ?seed ; rdf:subject ?neighbor }
    }
    ORDER BY ?fact
    LIMIT 24
    """,
    initNs={"kg": KG, "rdf": RDF},
)
_SOURCES = prepareQuery(
    """
    SELECT ?document ?chunk ?page ?number ?start ?end ?quote WHERE {
        ?fact kg:hasEvidence ?evidence .
        ?evidence kg:sourceDocument ?document ; kg:sourceChunk ?chunk ;
            kg:sourcePage ?page ; kg:startOffset ?start ; kg:endOffset ?end ;
            kg:quote ?quote .
        ?page kg:pageNumber ?number .
    }
    ORDER BY ?document ?page ?start ?chunk
    LIMIT 24
    """,
    initNs={"kg": KG},
)
_HINTS = {
    KG.hasPart: r"\b(parts?|components?|componenti|parti)\b",
    KG.partOf: r"\b(part of|belongs to|parte di|appartiene)\b",
    KG.hasException: r"\b(exceptions?|exemptions?|eccezion[ei]|derogh[ae])\b",
    KG.requires: r"\b(requir\w+|condition\w*|richied\w+|condizion\w*)\b",
    KG.uses: r"\b(us(es|ed|ing)|usa|usano|utilizz\w+)\b",
}


def _linked_entities(graph: Graph, question: str):
    matches = {}
    for entity, label in graph.subject_objects(RDFS.label):
        name = normalize_name(str(label))
        if len(name) > 1 and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", question):
            matches[entity] = max(len(name), matches.get(entity, 0))
    return sorted(matches, key=lambda entity: (-matches[entity], str(entity)))[:8]


def search_evidence(
    graph: Graph, question: str, *, hops: int = 2
) -> list["GraphEvidence"]:
    """Rank asserted edges near linked entities, then resolve their provenance."""
    if hops not in (1, 2):
        raise ValueError("Graph retrieval supports one or two hops.")
    question = normalize_name(question)[:4000]
    hints = {
        predicate
        for predicate, pattern in _HINTS.items()
        if re.search(pattern, question)
    }
    frontier = _linked_entities(graph, question)
    seeds = set(frontier)
    seen = set(seeds)
    ranked = {}
    for distance in range(1, hops + 1):
        next_frontier = []
        adjacency = []
        for seed in frontier:
            adjacency.extend(
                (seed, row)
                for row in graph.query(_ADJACENT, initBindings={"seed": seed})
            )
        inferred = Graph()
        if KG.hasPart in hints:
            premises = Graph()
            for _, row in adjacency:
                if row.p == KG.partOf:
                    premises.add((row.s, row.p, row.o))
            if premises:
                inferred = infer(premises)
        for seed, row in adjacency:
            # A match on an inverse prioritizes the asserted fact carrying the evidence.
            matches = (seed == row.s and row.p in hints) or (
                KG.hasPart in hints
                and row.p == KG.partOf
                and (seed, KG.hasPart, row.neighbor) in inferred
            )
            rank = (distance, not matches, row.neighbor not in seeds, str(row.fact))
            ranked[row.fact] = min(rank, ranked.get(row.fact, rank))
            if row.neighbor not in seen and len(next_frontier) < 16:
                seen.add(row.neighbor)
                next_frontier.append(row.neighbor)
        frontier = next_frontier

    hits = []
    for fact in sorted(ranked, key=ranked.__getitem__)[:60]:
        for row in graph.query(_SOURCES, initBindings={"fact": fact}):
            try:
                hit = _source(row)
            except (TypeError, ValueError):
                continue
            hits.append(hit)
            if len(hits) >= 200:
                return hits
    return hits


@dataclass(frozen=True, slots=True)
class GraphEvidence:
    document_id: UUID
    chunk_id: UUID
    span: DocumentSourceSpan

    def supports(self, chunk: DocumentRetrievedChunk) -> bool:
        if chunk.document_id != self.document_id:
            return False
        if not chunk.source_spans:
            return self.span.page_id == chunk.page_id and self.span.text in chunk.text
        return any(
            span.page_id == self.span.page_id
            and span.page_number == self.span.page_number
            and span.start_offset
            <= self.span.start_offset
            < self.span.end_offset
            <= span.end_offset
            and span.text[
                self.span.start_offset - span.start_offset : self.span.end_offset
                - span.start_offset
            ]
            == self.span.text
            for span in chunk.source_spans
        )


def _source(row) -> GraphEvidence:
    def id_of(uri, kind: str) -> UUID:
        prefix = f"{KG}{kind}/"
        if not str(uri).startswith(prefix):
            raise ValueError("Unexpected evidence URI.")
        return UUID(str(uri)[len(prefix) :])

    return GraphEvidence(
        id_of(row.document, "document"),
        id_of(row.chunk, "chunk"),
        DocumentSourceSpan(
            page_id=id_of(row.page, "page"),
            page_number=int(row.number),
            start_offset=int(row.start),
            end_offset=int(row.end),
            text=str(row.quote),
        ),
    )


class GraphRetrieval:
    def __init__(self, engine: Engine, *, max_bytes: int, hops: int):
        self.engine = engine
        self.max_bytes = max_bytes
        self.hops = hops

    def retrieve(
        self, query: str, top_k: int
    ) -> tuple[DocumentRetrievedChunks, str | None]:
        try:
            with Session(self.engine) as session:
                graph = GraphRepository(session).load_corpus(max_bytes=self.max_bytes)
            if not graph:
                return [], "not_indexed"
            hits = search_evidence(graph, query, hops=self.hops)
            with Session(self.engine) as session:
                chunks = PostgresDocumentRepository(session).get_retrieved_chunks(
                    list(dict.fromkeys(hit.chunk_id for hit in hits))
                )
        except GraphCorpusTooLarge:
            return [], "corpus_limit"
        except SQLAlchemyError as exc:
            logger.warning("Graph retrieval unavailable error=%s", type(exc).__name__)
            return [], "graph_unavailable"

        results = {}
        for hit in hits:
            chunk = chunks.get(hit.chunk_id)
            if (
                chunk is not None
                and hit.chunk_id not in results
                and hit.supports(chunk)
            ):
                results[hit.chunk_id] = chunk.model_copy(
                    update={"score": 1.0 / (len(results) + 1)}
                )
                if len(results) == top_k:
                    break
        return list(results.values()), None if results else "no_graph_evidence"
