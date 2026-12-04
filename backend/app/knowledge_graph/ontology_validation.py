"""Validate the compiled RDF of a draft before it can become active."""

from uuid import UUID

from rdflib import OWL, RDF, RDFS, SH, SKOS, XSD, BNode, Graph, Literal, URIRef

from ..models.ontology import OntologyEvidence, OntologyRelation, OntologySchema
from .domain_ontology import DomainVocabulary
from .rdf import KG

INVALID_ONTOLOGY = "Compiled ontology failed validation."


class OntologyValidationUnavailable(RuntimeError):
    """The optional SHACL validator could not be imported."""


def validate_ontology(
    turtle: str, schema: OntologySchema, collection_id: UUID, *, require_evidence: bool
) -> None:
    try:
        from pyshacl import validate
    except ImportError as exc:
        raise OntologyValidationUnavailable(
            "Ontology SHACL validator is unavailable."
        ) from exc

    try:
        graph = Graph().parse(data=turtle, format="turtle")
    except Exception as exc:
        # RDFLib reports malformed Turtle through several exception types.
        raise ValueError(INVALID_ONTOLOGY) from exc

    vocabulary = DomainVocabulary(schema, collection_id)
    entries = {
        vocabulary.class_uri(item.id): item for item in vocabulary.schema.classes
    } | {
        vocabulary.predicate_uri(item.id): item for item in vocabulary.schema.relations
    }
    shapes = Graph()
    evidence_shape = _evidence_shape(shapes)
    for node, item in entries.items():
        shape = BNode()
        shapes.add((shape, RDF.type, SH.NodeShape))
        shapes.add((shape, SH.targetNode, node))
        owl_type = (
            OWL.ObjectProperty if isinstance(item, OntologyRelation) else OWL.Class
        )
        _property_shape(shapes, shape, RDF.type, (SH.hasValue, owl_type))
        _property_shape(
            shapes,
            shape,
            SKOS.prefLabel,
            (SH.hasValue, Literal(item.label)),
            (SH.maxCount, Literal(1)),
        )
        if isinstance(item, OntologyRelation):
            for path, class_id in (
                (RDFS.domain, item.domain),
                (RDFS.range, item.range),
            ):
                _property_shape(
                    shapes,
                    shape,
                    path,
                    (SH.hasValue, vocabulary.class_uri(class_id)),
                    (SH.maxCount, Literal(1)),
                )
        _property_shape(
            shapes,
            shape,
            KG.definitionEvidence,
            (SH.node, evidence_shape),
            (SH.minCount, Literal(int(require_evidence))),
        )

    conforms, _, _ = validate(
        graph, shacl_graph=shapes, inference="none", do_owl_imports=False
    )
    if not conforms or any(
        not _evidence_matches(graph, node, item.evidence)
        for node, item in entries.items()
    ):
        raise ValueError(INVALID_ONTOLOGY)


def _property_shape(
    shapes: Graph,
    parent: BNode,
    path: URIRef,
    *constraints: tuple[URIRef, BNode | Literal | URIRef],
) -> None:
    shape = BNode()
    shapes.add((parent, SH.property, shape))
    shapes.add((shape, SH.path, path))
    for predicate, value in constraints:
        shapes.add((shape, predicate, value))


def _evidence_shape(shapes: Graph) -> BNode:
    shape = BNode()
    shapes.add((shape, RDF.type, SH.NodeShape))
    exactly_one = ((SH.minCount, Literal(1)), (SH.maxCount, Literal(1)))
    for path in (KG.sourceDocument, KG.sourcePage):
        _property_shape(shapes, shape, path, *exactly_one, (SH.nodeKind, SH.IRI))
    _property_shape(
        shapes,
        shape,
        KG.quote,
        *exactly_one,
        (SH.datatype, XSD.string),
        (SH.minLength, Literal(1)),
    )
    return shape


def _evidence_matches(
    graph: Graph, node: URIRef, evidence: list[OntologyEvidence]
) -> bool:
    # SHACL ensures each evidence node has one value for each of the three fields.
    actual = {
        (
            graph.value(citation, KG.sourceDocument),
            graph.value(citation, KG.sourcePage),
            str(graph.value(citation, KG.quote)),
        )
        for citation in graph.objects(node, KG.definitionEvidence)
    }
    expected = {
        (
            KG[f"document/{citation.document_id}"],
            KG[f"page/{citation.page_id}"],
            citation.quote,
        )
        for citation in evidence
    }
    return actual == expected
