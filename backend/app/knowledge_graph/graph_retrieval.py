"""Bounded SPARQL traversal over document-backed RDF assertions."""

import logging
import re
from collections import Counter
from dataclasses import dataclass
from itertools import islice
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
from ..services.document_structure import normalize_text
from .rdf import KG, infer, normalize_name
from .repository import GraphCorpusTooLarge, GraphRepository, GraphScopeUnavailable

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
        ?owner kg:hasEvidence ?evidence .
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
        if not (
            (entity, KG.hasEvidence, None) in graph
            or (None, RDF.subject, entity) in graph
            or (None, RDF.object, entity) in graph
        ):
            continue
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
    # Domain properties carry labels from the approved schema, not a hardcoded domain list.
    for predicate in set(graph.objects(None, RDF.predicate)):
        for label in graph.objects(predicate, RDFS.label):
            if set(_mention_terms(str(label))).intersection(_mention_terms(question)):
                hints.add(predicate)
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

    facts = sorted(ranked, key=ranked.__getitem__)[:60]
    return list(islice(_sources(graph, facts), 200))


def _sources(graph: Graph, owners):
    for owner in owners:
        for row in graph.query(_SOURCES, initBindings={"owner": owner}):
            try:
                yield _source(row)
            except (TypeError, ValueError):
                continue


def _mention_terms(text: str) -> list[str]:
    normalized = normalize_name(normalize_text(text))
    # Match common Italian/English cognates such as attenzione and attention.
    normalized = re.sub(r"zione\b", "tion", normalized)
    return [term for term in re.findall(r"\w+", normalized) if len(term) >= 5]


def _search_mentions(graph: Graph, query: str) -> list["GraphEvidence"]:
    query = normalize_name(query)[:4000]
    exact = set(_linked_entities(graph, query))
    terms = set(_mention_terms(query))
    ranked = {}
    for entity, label in graph.subject_objects(RDFS.label):
        if not (
            (entity, KG.hasEvidence, None) in graph
            or (None, RDF.subject, entity) in graph
            or (None, RDF.object, entity) in graph
        ):
            continue
        overlap = terms.intersection(_mention_terms(str(label)))
        if entity in exact or overlap:
            rank = (entity not in exact, -len(overlap), str(entity))
            ranked[entity] = min(rank, ranked.get(entity, rank))
    entities = sorted(ranked, key=ranked.__getitem__)[:24]
    return list(islice(_sources(graph, entities), 200))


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


def _supported_chunks(
    repository: PostgresDocumentRepository, hits: list[GraphEvidence]
) -> dict[UUID, tuple[DocumentRetrievedChunk, GraphEvidence]]:
    chunks = repository.get_retrieved_chunks(
        list(dict.fromkeys(hit.chunk_id for hit in hits))
    )
    supported = {}
    for hit in hits:
        chunk = chunks.get(hit.chunk_id)
        if chunk is not None and hit.chunk_id not in supported and hit.supports(chunk):
            supported[hit.chunk_id] = (chunk, hit)
    return supported


def _mention_context(
    repository: PostgresDocumentRepository, hits: list[GraphEvidence], query: str
) -> DocumentRetrievedChunks:
    supported = _supported_chunks(repository, hits)
    parents = repository.get_parent_chunks(
        list(
            dict.fromkeys(
                chunk.parent_id
                for chunk, _ in supported.values()
                if chunk.parent_id is not None
            )
        )
    )
    candidates = {}
    for chunk, evidence in supported.values():
        parent = parents.get(chunk.parent_id) if chunk.parent_id is not None else None
        if parent is not None and evidence.supports(parent):
            chunk = parent
        candidates.setdefault(chunk.chunk_id, chunk)
    terms = set(_mention_terms(query[:4000]))

    def rank(chunk: DocumentRetrievedChunk) -> int:
        counts = Counter(_mention_terms(chunk.text))
        return -sum(min(counts[term], 5) for term in terms)

    return sorted(candidates.values(), key=rank)


class GraphRetrieval:
    def __init__(
        self,
        engine: Engine,
        *,
        max_bytes: int,
        hops: int,
        collection_id: UUID | None = None,
        scoped: bool = False,
    ):
        self.engine = engine
        self.max_bytes = max_bytes
        self.hops = hops
        self.collection_id = collection_id
        self.scoped = scoped

    def retrieve(
        self, query: str, top_k: int
    ) -> tuple[DocumentRetrievedChunks, str | None]:
        try:
            with Session(self.engine) as session:
                graph = GraphRepository(
                    session, collection_id=self.collection_id, scoped=self.scoped
                ).load_corpus(max_bytes=self.max_bytes)
            if not graph:
                return [], "not_indexed"
            hits = search_evidence(graph, query, hops=self.hops)
            with Session(self.engine) as session:
                repository = PostgresDocumentRepository(
                    session, collection_id=self.collection_id, scoped=self.scoped
                )
                results = [
                    chunk for chunk, _ in _supported_chunks(repository, hits).values()
                ]
                status = None
                if not results:
                    results = _mention_context(
                        repository, _search_mentions(graph, query), query
                    )
                    status = "entity_mentions" if results else "no_graph_evidence"
        except GraphCorpusTooLarge:
            return [], "corpus_limit"
        except GraphScopeUnavailable as exc:
            return [], str(exc)
        except SQLAlchemyError as exc:
            logger.warning("Graph retrieval unavailable error=%s", type(exc).__name__)
            return [], "graph_unavailable"

        return [
            chunk.model_copy(update={"score": 1.0 / rank})
            for rank, chunk in enumerate(results[:top_k], start=1)
        ], status
