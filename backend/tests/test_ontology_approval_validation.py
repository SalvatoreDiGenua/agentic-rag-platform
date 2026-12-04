"""Exercise approval shapes with the compiler and the optional pySHACL package."""

from uuid import UUID

import pytest
from rdflib import OWL, RDF, RDFS, SKOS, BNode, Graph, Literal

from app.knowledge_graph.domain_ontology import compile_ontology, ontology_namespace
from app.knowledge_graph.ontology_validation import validate_ontology
from app.knowledge_graph.rdf import KG
from app.models.ontology import OntologySchema

COLLECTION_ID = UUID(int=1)
DOMAIN = ontology_namespace(COLLECTION_ID)
EVIDENCE = {
    "document_id": UUID(int=2),
    "page_id": UUID(int=3),
    "quote": "A machine is operated by a trained operator.",
}


@pytest.fixture(autouse=True)
def require_pyshacl():
    pytest.importorskip("pyshacl")


def proposal(*, evidence=True):
    citations = [EVIDENCE] if evidence else []
    return OntologySchema.model_validate(
        {
            "domain_name": "Machinery",
            "classes": [
                {"id": "Machine", "label": "Machine", "evidence": citations},
                {"id": "Operator", "label": "Operator", "evidence": citations},
            ],
            "relations": [
                {
                    "id": "operatedBy",
                    "label": "operated by",
                    "domain": "Machine",
                    "range": "Operator",
                    "evidence": citations,
                }
            ],
        }
    )


def validate(turtle, schema, *, require_evidence):
    validate_ontology(turtle, schema, COLLECTION_ID, require_evidence=require_evidence)


@pytest.mark.parametrize("require_evidence", [False, True])
def test_approval_shape_accepts_valid_compiled_ontology(require_evidence):
    schema = proposal(evidence=require_evidence)

    validate(
        compile_ontology(schema, COLLECTION_ID),
        schema,
        require_evidence=require_evidence,
    )


@pytest.mark.parametrize(
    ("operation", "triple"),
    [
        ("remove", (DOMAIN.operatedBy, RDFS.domain, DOMAIN.Machine)),
        ("set", (DOMAIN.operatedBy, RDFS.range, DOMAIN.ForeignType)),
        ("add", (DOMAIN.operatedBy, RDFS.range, DOMAIN.Machine)),
        ("remove", (DOMAIN.Machine, RDF.type, OWL.Class)),
        ("remove", (DOMAIN.operatedBy, RDF.type, OWL.ObjectProperty)),
        ("set", (DOMAIN.Machine, SKOS.prefLabel, Literal("Unexpected label"))),
        ("add", (DOMAIN.operatedBy, SKOS.prefLabel, Literal("Extra label"))),
    ],
)
def test_approval_shape_rejects_modified_vocabulary(operation, triple):
    schema = proposal()
    graph = Graph().parse(data=compile_ontology(schema, COLLECTION_ID), format="turtle")
    getattr(graph, operation)(triple)

    with pytest.raises(ValueError, match=r"^Compiled ontology failed validation\.$"):
        validate(graph.serialize(format="turtle"), schema, require_evidence=True)


def test_approval_rejects_malformed_turtle():
    with pytest.raises(ValueError, match=r"^Compiled ontology failed validation\.$"):
        validate(
            "<urn:machine <urn:predicate> <urn:operator> .",
            proposal(),
            require_evidence=True,
        )


def test_approval_shape_requires_evidence_per_term_when_required():
    schema = proposal(evidence=False)

    with pytest.raises(ValueError, match=r"^Compiled ontology failed validation\.$"):
        validate(compile_ontology(schema, COLLECTION_ID), schema, require_evidence=True)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (KG.sourceDocument, BNode()),
        (KG.sourcePage, Literal("a page")),
        (KG.quote, Literal("")),
        (KG.quote, Literal("A language-tagged quote", lang="en")),
    ],
)
def test_approval_shape_rejects_invalid_evidence_node(path, value):
    schema = proposal()
    graph = Graph().parse(data=compile_ontology(schema, COLLECTION_ID), format="turtle")
    citation = graph.value(DOMAIN.Machine, KG.definitionEvidence)
    graph.set((citation, path, value))

    with pytest.raises(ValueError, match=r"^Compiled ontology failed validation\.$"):
        validate(graph.serialize(format="turtle"), schema, require_evidence=True)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (KG.sourceDocument, KG[f"document/{UUID(int=4)}"]),
        (KG.sourcePage, KG[f"page/{UUID(int=4)}"]),
        (KG.quote, Literal("Different quote")),
    ],
)
def test_approval_rejects_substituted_evidence_in_optional_profile(path, value):
    schema = proposal()
    graph = Graph().parse(data=compile_ontology(schema, COLLECTION_ID), format="turtle")
    citation = graph.value(DOMAIN.operatedBy, KG.definitionEvidence)
    graph.set((citation, path, value))

    with pytest.raises(ValueError, match=r"^Compiled ontology failed validation\.$"):
        validate(graph.serialize(format="turtle"), schema, require_evidence=False)


def test_approval_rejects_dropped_evidence_in_optional_profile():
    schema = proposal()
    graph = Graph().parse(data=compile_ontology(schema, COLLECTION_ID), format="turtle")
    graph.remove((DOMAIN.operatedBy, KG.definitionEvidence, None))

    with pytest.raises(ValueError, match=r"^Compiled ontology failed validation\.$"):
        validate(graph.serialize(format="turtle"), schema, require_evidence=False)
