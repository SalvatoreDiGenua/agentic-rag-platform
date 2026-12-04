# Il vocabolario della raccolta usa identificatori RDF propri per interpretare classi e
# relazioni di dominio.

"""Compile validated collection schemas under server-owned RDF namespaces."""

import json
from uuid import UUID

from rdflib import OWL, RDF, RDFS, SKOS, BNode, Graph, Literal, Namespace, URIRef

from ..models.ontology import OntologySchema
from .rdf import KG, Predicate


def ontology_namespace(collection_id: UUID) -> Namespace:
    return Namespace(f"{KG}collection/{UUID(str(collection_id))}/ontology#")


class DomainVocabulary:
    """The only class/property identifiers the extractor and RDF writer accept."""

    def __init__(self, schema: OntologySchema, collection_id: UUID):
        # Revalidate even existing models: editor code can mutate their fields.
        self.schema = OntologySchema.model_validate(
            schema.model_dump() if isinstance(schema, OntologySchema) else schema
        )
        self.collection_id = UUID(str(collection_id))
        self.namespace = ontology_namespace(self.collection_id)
        self.classes = {item.id: item for item in self.schema.classes}
        self.relations = {item.id: item for item in self.schema.relations}

    @property
    def class_ids(self) -> tuple[str, ...]:
        return ("Entity", "Concept", *self.classes)

    @property
    def predicate_ids(self) -> tuple[str, ...]:
        return (*tuple(str(value) for value in Predicate), *self.relations)

    def class_uri(self, class_id: str) -> URIRef:
        if class_id in ("Entity", "Concept"):
            return KG[class_id]
        if class_id not in self.classes:
            raise ValueError("Class is outside the active ontology.")
        return self.namespace[class_id]

    def predicate_uri(self, predicate_id: str) -> URIRef:
        if predicate_id in Predicate:
            return KG[predicate_id]
        if predicate_id not in self.relations:
            raise ValueError("Predicate is outside the active ontology.")
        return self.namespace[predicate_id]

    def is_subclass(self, actual: str, expected: str) -> bool:
        if actual not in self.class_ids or expected not in self.class_ids:
            return False
        while actual != expected:
            if actual == "Entity":
                return False
            actual = (
                self.classes[actual].parent_id or "Entity"
                if actual in self.classes
                else "Entity"
            )
        return True

    def validate_relation(self, subject_kind: str, predicate: str, object_kind: str):
        if predicate not in self.predicate_ids:
            raise ValueError("Predicate is outside the active ontology.")
        domain, range_ = "Entity", "Concept" if predicate == "hasConcept" else "Entity"
        if relation := self.relations.get(predicate):
            domain, range_ = relation.domain, relation.range
        if not self.is_subclass(subject_kind, domain) or not self.is_subclass(
            object_kind, range_
        ):
            raise ValueError("Relation endpoints violate ontology domain/range.")

    def prompt(self) -> str:
        # Evidence is retained in proposal/RDF, not repeated for every chunk.
        def term(item):
            return {
                "id": item.id,
                "label": item.label[:120],
                "description": item.description[:160],
                "synonyms": [value[:60] for value in item.synonyms[:3]],
            }

        compact = {
            "classes": [
                dict(term(item), parent_id=item.parent_id)
                for item in self.schema.classes
            ],
            "relations": [
                dict(term(item), domain=item.domain, range=item.range)
                for item in self.schema.relations
            ],
        }
        return (
            "\nThe active collection ontology follows. Use only the listed class IDs "
            "and predicate IDs. Generic Entity/Concept and generic predicates remain "
            "available. Obey each predicate's domain/range, including class ancestry. "
            "For named instances, supply an identifying description only when an "
            "explicit definition is present verbatim in the quote; otherwise omit it.\n"
            + json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
        )


def compile_ontology(schema: OntologySchema, collection_id: UUID) -> str:
    """Serialize JSON schema safely; model text is always an RDF literal."""
    vocabulary = DomainVocabulary(schema, collection_id)
    graph = Graph()
    graph.bind("kg", KG)
    graph.bind("domain", vocabulary.namespace)
    graph.bind("skos", SKOS)
    ontology = vocabulary.namespace["ontology"]
    graph.add((ontology, RDF.type, OWL.Ontology))
    graph.add((ontology, OWL.imports, KG.ontology))
    graph.add((ontology, RDFS.label, Literal(vocabulary.schema.domain_name)))
    graph.add((ontology, RDFS.comment, Literal(vocabulary.schema.domain_description)))
    for item in vocabulary.schema.classes:
        node = vocabulary.class_uri(item.id)
        graph.add((node, RDF.type, OWL.Class))
        graph.add(
            (node, RDFS.subClassOf, vocabulary.class_uri(item.parent_id or "Entity"))
        )
        _add_metadata(graph, node, item)
    for item in vocabulary.schema.relations:
        node = vocabulary.predicate_uri(item.id)
        graph.add((node, RDF.type, OWL.ObjectProperty))
        graph.add((node, RDFS.subPropertyOf, KG.relatedTo))
        graph.add((node, RDFS.domain, vocabulary.class_uri(item.domain)))
        graph.add((node, RDFS.range, vocabulary.class_uri(item.range)))
        _add_metadata(graph, node, item)
    return graph.serialize(format="turtle")


def _add_metadata(graph: Graph, node: URIRef, item) -> None:
    preferred = Literal(item.label)
    graph.add((node, RDFS.label, preferred))
    graph.add((node, SKOS.prefLabel, preferred))
    graph.add((node, RDFS.comment, Literal(item.description)))
    for synonym in item.synonyms:
        alternate = Literal(synonym)
        graph.add((node, RDFS.label, alternate))
        if alternate != preferred:
            graph.add((node, SKOS.altLabel, alternate))
    # Proposal evidence is kept distinct from asserted instance evidence.
    for evidence in item.evidence:
        source = BNode()
        graph.add((node, RDFS.seeAlso, KG[f"page/{evidence.page_id}"]))
        graph.add((node, KG.definitionEvidence, source))
        graph.add((source, KG.sourceDocument, KG[f"document/{evidence.document_id}"]))
        graph.add((source, KG.sourcePage, KG[f"page/{evidence.page_id}"]))
        graph.add((source, KG.quote, Literal(evidence.quote)))
