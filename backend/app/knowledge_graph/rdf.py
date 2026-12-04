# La rappresentazione RDF collega le affermazioni alle citazioni e usa identificatori
# stabili per unirle tra documenti.

"""Versioned ontology and RDF representation of document-backed assertions."""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING
from unicodedata import normalize
from uuid import UUID

from owlrl import DeductiveClosure, OWLRL_Semantics
from rdflib import RDF, RDFS, Graph, Literal, Namespace, URIRef

from ..models.document import DocumentSourceSpan

if TYPE_CHECKING:
    from .domain_ontology import DomainVocabulary

KG = Namespace("https://salvatoredigenua.github.io/agentic-rag-platform/kg/")
ONTOLOGY_VERSION = "1"


class Predicate(StrEnum):
    RELATED_TO = "relatedTo"
    PART_OF = "partOf"
    REQUIRES = "requires"
    USES = "uses"
    HAS_EXCEPTION = "hasException"
    HAS_CONCEPT = "hasConcept"


def normalize_name(name: str) -> str:
    return " ".join(normalize("NFKC", name).casefold().split())


def _stable_uri(kind: str, *parts: str) -> URIRef:
    key = json.dumps(parts, ensure_ascii=False).encode()
    return KG[f"{kind}/{sha256(key).hexdigest()}"]


@dataclass(frozen=True, slots=True)
class Entity:
    name: str
    kind: str = "Entity"
    scope: UUID | None = None
    description: str | None = None
    aliases: tuple[str, ...] = ()
    collection_id: UUID | None = None
    identity: str | None = None

    @property
    def uri(self) -> URIRef:
        return _stable_uri(
            "entity",
            self.kind,
            str(self.scope or ""),
            normalize_name(self.name),
            *(
                [str(self.collection_id), self.identity or ""]
                if self.collection_id
                else []
            ),
        )


@dataclass(frozen=True, slots=True)
class Fact:
    subject: Entity
    predicate: Predicate | str
    object: Entity

    @property
    def uri(self) -> URIRef:
        return _stable_uri(
            "relation", self.subject.uri, self.predicate, self.object.uri
        )


@dataclass(frozen=True, slots=True)
class Evidence:
    document_id: UUID
    chunk_id: UUID
    span: DocumentSourceSpan

    @property
    def document_uri(self) -> URIRef:
        return KG[f"document/{self.document_id}"]

    @property
    def page_uri(self) -> URIRef:
        return KG[f"page/{self.span.page_id}"]

    @property
    def chunk_uri(self) -> URIRef:
        return KG[f"chunk/{self.chunk_id}"]

    @property
    def uri(self) -> URIRef:
        return _stable_uri(
            "evidence",
            self.document_uri,
            self.chunk_uri,
            self.page_uri,
            str(self.span.start_offset),
            str(self.span.end_offset),
        )


def load_ontology() -> Graph:
    path = Path(__file__).with_name("ontology") / f"v{ONTOLOGY_VERSION}.ttl"
    return Graph().parse(path, format="turtle")


def build_document_graph(
    document_id: UUID,
    statements: Iterable[tuple[Fact, Evidence]],
    *,
    mentions: Iterable[tuple[Entity, Evidence]] = (),
    vocabulary: "DomainVocabulary | None" = None,
) -> Graph:
    graph = Graph()
    graph.bind("kg", KG)
    document = KG[f"document/{document_id}"]
    graph.add((document, RDF.type, KG.Document))

    for entity, evidence in mentions:
        _add_entity(graph, entity, vocabulary)
        _add_evidence(graph, document_id, entity.uri, evidence)

    for fact, evidence in statements:
        if vocabulary:
            vocabulary.validate_relation(
                fact.subject.kind, str(fact.predicate), fact.object.kind
            )
        elif fact.predicate not in Predicate:
            raise ValueError("Predicate is outside the generic ontology.")
        elif fact.predicate == Predicate.HAS_CONCEPT and fact.object.kind != "Concept":
            raise ValueError("hasConcept requires a Concept object.")
        for entity in (fact.subject, fact.object):
            _add_entity(graph, entity, vocabulary)
        subject, predicate, object_ = (
            fact.subject.uri,
            vocabulary.predicate_uri(str(fact.predicate))
            if vocabulary
            else KG[fact.predicate],
            fact.object.uri,
        )
        statement = fact.uri
        _add_evidence(graph, document_id, statement, evidence)
        for triple in (
            (subject, predicate, object_),
            (statement, RDF.type, KG.Relation),
            (statement, RDF.subject, subject),
            (statement, RDF.predicate, predicate),
            (statement, RDF.object, object_),
        ):
            graph.add(triple)
    return graph


def _add_entity(
    graph: Graph, entity: Entity, vocabulary: "DomainVocabulary | None"
) -> None:
    if vocabulary:
        if entity.collection_id != vocabulary.collection_id:
            raise ValueError("Entity belongs to a different collection.")
        kind = vocabulary.class_uri(entity.kind)
    else:
        if entity.kind not in ("Entity", "Concept"):
            raise ValueError("Class is outside the generic ontology.")
        kind = KG[entity.kind]
    graph.add((entity.uri, RDF.type, kind))
    graph.add((entity.uri, RDFS.label, Literal(entity.name)))
    for alias in entity.aliases:
        graph.add((entity.uri, RDFS.label, Literal(alias)))
    if entity.description:
        graph.add((entity.uri, RDFS.comment, Literal(entity.description)))


def _add_evidence(
    graph: Graph, document_id: UUID, node: URIRef, evidence: Evidence
) -> None:
    if evidence.document_id != document_id:
        raise ValueError("Evidence belongs to a different document.")
    document, page, chunk = evidence.document_uri, evidence.page_uri, evidence.chunk_uri
    source, span = evidence.uri, evidence.span
    for triple in (
        (node, KG.hasEvidence, source),
        (source, RDF.type, KG.Evidence),
        (source, KG.sourceDocument, document),
        (source, KG.sourcePage, page),
        (source, KG.sourceChunk, chunk),
        (source, KG.quote, Literal(span.text)),
        (source, KG.startOffset, Literal(span.start_offset)),
        (source, KG.endOffset, Literal(span.end_offset)),
        (document, KG.hasPage, page),
        (page, RDF.type, KG.Page),
        (page, KG.pageNumber, Literal(span.page_number)),
        (page, KG.hasChunk, chunk),
        (chunk, RDF.type, KG.Chunk),
    ):
        graph.add(triple)


def infer(asserted: Graph, *, ontology: Graph | None = None) -> Graph:
    """Return the OWL-RL delta, without modifying assertions or their sources."""
    ontology = load_ontology() + (ontology if ontology is not None else Graph())
    closure = ontology + asserted
    DeductiveClosure(OWLRL_Semantics).expand(closure)
    return closure - ontology - asserted
