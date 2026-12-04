# Il recupero sul grafo restituisce passaggi verificabili nei documenti a partire da
# entità e relazioni RDF.

"""Bounded SPARQL traversal over document-backed RDF assertions."""

import logging
import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import chain, islice
from threading import Lock
from typing import Literal
from uuid import UUID

from rapidfuzz.fuzz import ratio as string_similarity
from rdflib import RDF, RDFS, Graph, URIRef
from rdflib.term import Node
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..models.document import (
    DocumentRetrievedChunk,
    DocumentRetrievedChunks,
    DocumentSourceSpan,
)
from ..models.query_understanding import EntityCandidate
from ..repositories.document.postgres import PostgresDocumentRepository
from ..services.document_structure import normalize_text
from .rdf import KG, infer, normalize_name
from .repository import (
    GraphCorpus,
    GraphCorpusTooLarge,
    GraphRepository,
    GraphScopeUnavailable,
)

logger = logging.getLogger(__name__)

_ADJACENT = f"PREFIX kg: <{KG}>\nPREFIX rdf: <{RDF}>\n" + (
    """
    SELECT ?seed ?fact ?s ?p ?o ?neighbor WHERE {
        ?fact a kg:Relation ; rdf:subject ?s ; rdf:predicate ?p ; rdf:object ?o .
        { ?fact rdf:subject ?seed ; rdf:object ?neighbor }
        UNION
        { ?fact rdf:object ?seed ; rdf:subject ?neighbor }
    }
    ORDER BY ?fact
    LIMIT 24
    """
)
_SOURCES = f"PREFIX kg: <{KG}>\n" + (
    """
    SELECT ?owner ?document ?chunk ?page ?number ?start ?end ?quote WHERE {
        ?owner kg:hasEvidence ?evidence .
        ?evidence kg:sourceDocument ?document ; kg:sourceChunk ?chunk ;
            kg:sourcePage ?page ; kg:startOffset ?start ; kg:endOffset ?end ;
            kg:quote ?quote .
        ?page kg:pageNumber ?number .
    }
    ORDER BY ?document ?page ?start ?chunk
    LIMIT 24
    """
)
_HINTS = {
    KG.hasPart: r"\b(parts?|components?|componenti|parti)\b",
    KG.partOf: r"\b(part of|belongs to|parte di|appartiene)\b",
    KG.hasException: r"\b(exceptions?|exemptions?|eccezion[ei]|derogh[ae])\b",
    KG.requires: r"\b(requir\w+|condition\w*|richied\w+|condizion\w*)\b",
    KG.uses: r"\b(us(es|ed|ing)|usa|usano|utilizz\w+)\b",
}


def _entity_labels(graph: Graph) -> Iterator[tuple[Node, str]]:
    for entity, label in graph.subject_objects(RDFS.label):
        if (
            (entity, KG.hasEvidence, None) in graph
            or (None, RDF.subject, entity) in graph
            or (None, RDF.object, entity) in graph
        ):
            yield entity, str(label)


def _linked_entities(graph: Graph, question: str):
    matches = {}
    for entity, label in _entity_labels(graph):
        name = normalize_name(label)
        if len(name) > 1 and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", question):
            matches[entity] = max(len(name), matches.get(entity, 0))
    return sorted(matches, key=lambda entity: (-matches[entity], str(entity)))[:8]


def search_evidence(
    graph: Graph, question: str, *, hops: int = 2, seed_ids: Sequence[str] | None = None
) -> list["GraphEvidence"]:
    """Rank asserted edges near linked entities, then resolve their provenance."""
    facts, _ = _search_neighborhood(graph, question, hops=hops, seed_ids=seed_ids)
    return list(islice(_sources(graph, facts), 200))


def _search_neighborhood(
    graph: Graph,
    question: str,
    *,
    hops: int,
    seed_ids: Sequence[str] | None,
    collect_paths: bool = False,
) -> tuple[list[URIRef], list[tuple[URIRef, URIRef]]]:
    if hops not in (1, 2):
        raise ValueError("Graph retrieval supports one or two hops.")
    question = normalize_name(question)[:4000]
    hints = {
        predicate
        for predicate, pattern in _HINTS.items()
        if re.search(pattern, question)
    }
    # Domain properties carry labels from the approved schema, not a hardcoded domain list.
    question_terms = set(_mention_terms(question))
    for predicate in set(graph.objects(None, RDF.predicate)):
        for label in graph.objects(predicate, RDFS.label):
            if question_terms.intersection(_mention_terms(str(label))):
                hints.add(predicate)
    frontier = (
        _linked_entities(graph, question)
        if seed_ids is None
        else [URIRef(value) for value in seed_ids]
    )
    seeds = set(frontier)
    seen = set(seeds)
    ranked = {}
    predecessors: dict[URIRef, list[tuple[URIRef, URIRef]]] = {}
    paths: dict[tuple[URIRef, URIRef], None] = {}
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
            if collect_paths and distance == 1 and row.neighbor not in seeds:
                predecessors.setdefault(row.neighbor, []).append((seed, row.fact))
            if collect_paths and distance == 2:
                for origin, first in predecessors.get(seed, ()):
                    if first != row.fact and row.neighbor != origin:
                        paths[(first, row.fact)] = None
        frontier = next_frontier

    facts = sorted(ranked, key=ranked.__getitem__)[:60]
    if not collect_paths:
        return facts, []
    selected = set(facts)
    ordered_paths = sorted(
        (path for path in paths if selected.issuperset(path)),
        key=lambda path: (ranked[path[0]], ranked[path[1]]),
    )
    return facts, ordered_paths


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
    for entity, label in _entity_labels(graph):
        overlap = terms.intersection(_mention_terms(label))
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
    owner: str = ""

    def supports(self, chunk: DocumentRetrievedChunk) -> bool:
        if chunk.document_id != self.document_id:
            return False
        if not chunk.source_spans:
            return self.span.page_id == chunk.page_id and self.span.text in chunk.text
        if normalize_text(self.span.text) not in normalize_text(chunk.text):
            return False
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
        owner=str(row.owner),
    )


@dataclass(frozen=True, slots=True)
class GraphPremise:
    assertion_id: str
    evidence: tuple[GraphEvidence, ...]


@dataclass(frozen=True, slots=True)
class GraphPath:
    premises: tuple[GraphPremise, ...]

    # Un cammino è citabile se ogni premessa conserva almeno un passaggio di supporto.
    def restrict(self, chunk_ids: set[UUID]) -> "GraphPath | None":
        restricted = []
        for premise in self.premises:
            evidence = tuple(
                hit for hit in premise.evidence if hit.chunk_id in chunk_ids
            )
            if not evidence:
                return None
            restricted.append(GraphPremise(premise.assertion_id, evidence))
        return GraphPath(tuple(restricted))


def _supported_evidence(
    repository: PostgresDocumentRepository,
    hits: list[GraphEvidence],
    *,
    verify_legacy: bool,
):
    chunks = repository.get_retrieved_chunks(
        list(dict.fromkeys(hit.chunk_id for hit in hits))
    )
    pages = {}
    for hit in hits:
        chunk = chunks.get(hit.chunk_id)
        if chunk is None or not hit.supports(chunk):
            continue
        if verify_legacy and not chunk.source_spans:
            span = hit.span
            if span.page_id not in pages:
                pages[span.page_id] = repository.get_document_page(span.page_id)
            page = pages[span.page_id]
            if (
                page is None
                or page.document_id != hit.document_id
                or not span.matches_page(page)
            ):
                continue
        yield chunk, hit


def _verified_assertions(
    repository: PostgresDocumentRepository, hits: list[GraphEvidence]
) -> tuple[DocumentRetrievedChunks, dict[str, list[GraphEvidence]]]:
    selected: dict[UUID, DocumentRetrievedChunk] = {}
    proofs: dict[str, list[GraphEvidence]] = {}
    for chunk, evidence in _supported_evidence(repository, hits, verify_legacy=True):
        selected.setdefault(evidence.chunk_id, chunk)
        proofs.setdefault(evidence.owner, []).append(evidence)
    return list(selected.values()), proofs


def _supported_chunks(
    repository: PostgresDocumentRepository,
    hits: list[GraphEvidence],
    *,
    verify_legacy: bool = False,
) -> dict[UUID, tuple[DocumentRetrievedChunk, GraphEvidence]]:
    supported = {}
    for chunk, hit in _supported_evidence(
        repository, hits, verify_legacy=verify_legacy
    ):
        supported.setdefault(hit.chunk_id, (chunk, hit))
    return supported


def _mention_context(
    repository: PostgresDocumentRepository,
    hits: list[GraphEvidence],
    query: str,
    *,
    descriptions: Sequence[str] | None = None,
    preserve_leaves: bool = False,
    verify_legacy: bool = False,
) -> DocumentRetrievedChunks:
    def defining(hit: GraphEvidence) -> bool:
        return any(description in hit.span.text for description in descriptions or ())

    if descriptions is not None:
        # Keep a defining quote when the same chunk also supports a relation/intro.
        hits = sorted(hits, key=lambda hit: not defining(hit))
    supported = _supported_chunks(repository, hits, verify_legacy=verify_legacy)
    parents = {}
    if not preserve_leaves:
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
        has_definition = bool(chunk.source_spans) and defining(evidence)
        parent = parents.get(chunk.parent_id) if chunk.parent_id is not None else None
        if parent is not None and evidence.supports(parent):
            chunk = parent
        previous = candidates.get(chunk.chunk_id)
        if previous is None or has_definition:
            candidates[chunk.chunk_id] = (chunk, evidence, has_definition)
    terms = set(_mention_terms(query[:4000]))

    def rank(candidate):
        chunk, evidence, has_definition = candidate
        counts = Counter(_mention_terms(chunk.text))
        overlap = -sum(min(counts[term], 5) for term in terms)
        if descriptions is None:
            return (overlap,)
        page = chunk.page_number or min(
            (span.page_number for span in chunk.source_spans),
            default=evidence.span.page_number,
        )
        return (not has_definition, overlap, page, str(chunk.chunk_id))

    return [chunk for chunk, _, _ in sorted(candidates.values(), key=rank)]


@dataclass
class GraphRetrievalResult:
    chunks: DocumentRetrievedChunks
    status: str | None
    matched_entity_ids: tuple[str, ...] | None = None
    paths: tuple[GraphPath, ...] = ()
    query_status: str | None = None


class GraphRetrieval:
    def __init__(
        self,
        engine: Engine,
        *,
        max_bytes: int,
        hops: int,
        collection_id: UUID | None = None,
        scoped: bool = False,
        verify_paths: bool = False,
        allow_partial: bool = False,
    ):
        self.engine = engine
        self.max_bytes = max_bytes
        self.hops = hops
        self.collection_id = collection_id
        self.scoped = scoped
        self.verify_paths = verify_paths
        self.allow_partial = allow_partial
        self._snapshot_lock = Lock()
        self._snapshot_loaded = False
        self._graph: Graph | None = None
        self._corpus: GraphCorpus | None = None
        self._snapshot_status: str | None = None
        self._labels: dict[str, list[str]] | None = None

    def _snapshot(self) -> tuple[Graph | None, str | None]:
        with self._snapshot_lock:
            if not self._snapshot_loaded:
                try:
                    with Session(self.engine) as session:
                        corpus = GraphRepository(
                            session,
                            collection_id=self.collection_id,
                            scoped=self.scoped,
                        ).load_corpus_with_coverage(
                            max_bytes=self.max_bytes,
                            allow_partial=self.allow_partial,
                            reuse_read_only_snapshot=True,
                        )
                    self._corpus = corpus
                    if not corpus.indexed_documents or (
                        not self.allow_partial and not corpus.graph
                    ):
                        self._snapshot_status = "not_indexed"
                    elif self.allow_partial and not corpus.evidence_documents:
                        self._snapshot_status = "no_graph_evidence"
                    else:
                        self._graph = corpus.graph
                        if (
                            self.allow_partial
                            and corpus.indexed_documents < corpus.total_documents
                        ):
                            self._snapshot_status = "partial_coverage"
                except GraphCorpusTooLarge:
                    self._snapshot_status = "corpus_limit"
                except GraphScopeUnavailable as exc:
                    self._snapshot_status = str(exc)
                except SQLAlchemyError as exc:
                    logger.warning(
                        "Graph retrieval unavailable error=%s", type(exc).__name__
                    )
                    self._snapshot_status = "graph_unavailable"
                self._snapshot_loaded = True
            return self._graph, self._snapshot_status

    def coverage(self) -> dict[str, int | str] | None:
        self._snapshot()
        if self._corpus is None:
            return None
        return {
            "indexed_documents": self._corpus.indexed_documents,
            "evidence_documents": self._corpus.evidence_documents,
            "total_documents": self._corpus.total_documents,
            "ontology_version": self._corpus.ontology_version,
        }

    @staticmethod
    def _eligible_labels(graph: Graph) -> dict[str, list[str]]:
        labels: dict[str, list[str]] = {}
        for entity, label in _entity_labels(graph):
            if value := label.strip():
                labels.setdefault(str(entity), []).append(value)
        return labels

    def _snapshot_labels(self, graph: Graph) -> dict[str, list[str]]:
        with self._snapshot_lock:
            if self._labels is None:
                self._labels = self._eligible_labels(graph)
            return self._labels

    def candidate_entities(
        self, query: str, *, limit: int = 64
    ) -> list[EntityCandidate]:
        graph, _ = self._snapshot()
        if not graph:
            return []
        question = normalize_name(query[:4000])
        query_tokens = set(re.findall(r"\w+", question))
        long_tokens = {token for token in query_tokens if len(token) >= 5}
        candidates = []
        for uri, values in self._snapshot_labels(graph).items():
            ordered = sorted(values, key=lambda value: (normalize_name(value), value))
            unique = {}
            for value in ordered:
                emitted = value[:120].strip()
                unique.setdefault(normalize_name(emitted), emitted)
            labels = list(unique.values())[:3]
            normalized = [normalize_name(value) for value in ordered]
            boundary = any(
                re.search(rf"(?<!\w){re.escape(label)}(?!\w)", question)
                for label in normalized
            )
            tokens = {
                token
                for label in normalized
                for token in re.findall(r"\w+", label)
                if len(token) >= 5
            }
            overlap = len(tokens & long_tokens)
            ratio = max(
                (
                    string_similarity(left, right, processor=None, score_cutoff=85)
                    / 100
                    for left in long_tokens
                    for right in tokens
                ),
                default=0.0,
            )
            short = any(2 <= len(label) <= 4 for label in normalized)
            candidates.append(
                (
                    (not boundary, -overlap, -ratio, not short, uri),
                    EntityCandidate(uri=uri, labels=labels),
                )
            )
        candidates.sort(key=lambda item: item[0])
        return [candidate for _, candidate in candidates[: max(0, min(limit, 64))]]

    def resolve_seed_ids(
        self, query: str, entity_ids: Sequence[str] = ()
    ) -> tuple[str, ...]:
        graph, _ = self._snapshot()
        if not graph:
            return ()
        eligible = self._snapshot_labels(graph)
        explicit = (value for value in entity_ids if value in eligible)
        literal = (
            str(entity)
            for entity in _linked_entities(graph, normalize_name(query[:4000]))
        )
        return tuple(islice(dict.fromkeys((*explicit, *literal)), 8))

    def retrieve(
        self, query: str, top_k: int
    ) -> tuple[DocumentRetrievedChunks, str | None]:
        result = self.retrieve_detailed(query, top_k)
        return result.chunks, result.status

    def retrieve_detailed(
        self,
        query: str,
        top_k: int,
        *,
        entity_ids: Sequence[str] = (),
        intent: Literal["search", "definition"] = "search",
        preserve_leaves: bool = False,
    ) -> GraphRetrievalResult:
        graph, coverage_status = self._snapshot()
        if not graph:
            return GraphRetrievalResult([], coverage_status, ())
        seeds = self.resolve_seed_ids(query, entity_ids)
        preserve_leaves = preserve_leaves or self.verify_paths
        paths: list[GraphPath] = []
        try:
            if self.verify_paths:
                facts, candidate_paths = _search_neighborhood(
                    graph, query, hops=self.hops, seed_ids=seeds, collect_paths=True
                )
                hits = list(islice(_sources(graph, facts), 200))
            else:
                hits = search_evidence(graph, query, hops=self.hops, seed_ids=seeds)
            with Session(self.engine) as session:
                repository = PostgresDocumentRepository(
                    session, collection_id=self.collection_id, scoped=self.scoped
                )
                proofs: dict[str, list[GraphEvidence]] = {}
                if self.verify_paths:
                    verified, proofs = _verified_assertions(repository, hits)
                    hits = [
                        hit
                        for hits_for_fact in proofs.values()
                        for hit in hits_for_fact
                    ]
                descriptions = None
                if intent == "definition":
                    descriptions = tuple(
                        str(description)
                        for seed in seeds
                        for description in graph.objects(URIRef(seed), RDFS.comment)
                        if str(description).strip()
                    )
                    # Direct seeds and traversed assertions share the source budget.
                    seed_hits = _sources(graph, [URIRef(seed) for seed in seeds])
                    merged = list(islice(chain(seed_hits, hits), 200))
                    results = _mention_context(
                        repository,
                        merged,
                        query,
                        descriptions=descriptions,
                        preserve_leaves=preserve_leaves,
                        verify_legacy=self.verify_paths,
                    )
                else:
                    results = (
                        verified
                        if self.verify_paths
                        else [
                            chunk
                            for chunk, _ in _supported_chunks(repository, hits).values()
                        ]
                    )
                status = None
                if not results:
                    mention_hits = _search_mentions(graph, query)
                    if intent == "search":
                        seed_hits = list(
                            islice(
                                _sources(graph, [URIRef(seed) for seed in seeds]), 200
                            )
                        )
                        mention_hits = seed_hits + mention_hits
                    results = _mention_context(
                        repository,
                        mention_hits,
                        query,
                        descriptions=descriptions,
                        preserve_leaves=preserve_leaves,
                        verify_legacy=self.verify_paths,
                    )
                    status = "entity_mentions" if results else "no_graph_evidence"
                elif intent == "definition":
                    if self.verify_paths:
                        supported_ids = {chunk.chunk_id for chunk in verified}
                        if all(
                            chunk.chunk_id not in supported_ids
                            for chunk in results[:top_k]
                        ):
                            status = "entity_mentions"
                    elif not hits:
                        status = "entity_mentions"
                if self.verify_paths and proofs:
                    chosen = {chunk.chunk_id for chunk in results[:top_k]}
                    for first, second in candidate_paths:
                        first_hits = tuple(proofs.get(str(first), ()))
                        second_hits = tuple(proofs.get(str(second), ()))
                        path = GraphPath(
                            (
                                GraphPremise(str(first), first_hits),
                                GraphPremise(str(second), second_hits),
                            )
                        ).restrict(chosen)
                        if path is not None:
                            paths.append(path)
                        if len(paths) == 60:
                            break
        except GraphCorpusTooLarge:
            return GraphRetrievalResult([], "corpus_limit", seeds)
        except GraphScopeUnavailable as exc:
            return GraphRetrievalResult([], str(exc), seeds)
        except SQLAlchemyError as exc:
            logger.warning("Graph retrieval unavailable error=%s", type(exc).__name__)
            return GraphRetrievalResult([], "graph_unavailable", seeds)

        return GraphRetrievalResult(
            [
                chunk.model_copy(update={"score": 1.0 / rank})
                for rank, chunk in enumerate(results[:top_k], start=1)
            ],
            coverage_status or status,
            seeds,
            tuple(paths),
            query_status=status,
        )
