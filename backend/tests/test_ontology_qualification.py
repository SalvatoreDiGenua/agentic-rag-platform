import sys
from uuid import uuid4

import pytest
from rdflib import RDF, Graph, URIRef

from app.knowledge_graph.checkpoints import GraphContinuation
from app.knowledge_graph.domain_ontology import DomainVocabulary
from app.knowledge_graph.rdf import KG
from app.models.ontology import OntologySchema
from benchmarks import graph_build
from benchmarks.graph_build import (
    OntologyExtraction,
    OntologyFact,
    OntologyGold,
    entity_candidate_counts,
    evaluate_ontology,
    verify_ontology_holdout,
)
from benchmarks.ontology_shapes import build_candidate_shapes


def example_schema():
    return OntologySchema.model_validate(
        {
            "domain_name": "Organizations",
            "classes": [
                {"id": "Person", "label": "Person"},
                {"id": "Team", "label": "Team"},
            ],
            "relations": [
                {"id": "leads", "label": "Leads", "domain": "Person", "range": "Team"},
                {"id": "joins", "label": "Joins", "domain": "Person", "range": "Team"},
                {"id": "runs", "label": "Runs", "domain": "Team", "range": "Person"},
            ],
        }
    )


def test_entity_candidate_counts_are_bounded_and_scope_qualified():
    first, second = uuid4(), uuid4()
    similar = [(first, "Person", "Anna Rossi"), (second, "Person", "Ana Rossi")]
    unrelated = [
        (first, "Team", "Ana Rossi"),
        (first, "Person", "Ana Rossi"),
    ]
    assert entity_candidate_counts([]) == {
        "considered": 0,
        "omitted": 0,
        "cross_document_candidates": 0,
    }
    assert entity_candidate_counts(similar + unrelated + similar[:1]) == {
        "considered": 4,
        "omitted": 0,
        "cross_document_candidates": 1,
    }
    rows = [(first, "Person", f"Fixture {index:03d}") for index in range(501)]
    expected = {"considered": 500, "omitted": 1, "cross_document_candidates": 0}
    assert (
        entity_candidate_counts(rows)
        == entity_candidate_counts(reversed(rows))
        == expected
    )


def test_qualification_cli_does_not_write_partial_report(monkeypatch, tmp_path):
    gold, output = tmp_path / "gold.json", tmp_path / "report.json"
    gold.write_text(OntologyGold(classes=("Team",)).model_dump_json(), encoding="utf-8")
    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg://usability_test:usability_local_test@127.0.0.1:55434/usability_ingestion_test",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "graph_build",
            "--ontology-gold",
            str(gold),
            "--output",
            str(output),
            "--dev-collection-id",
            str(uuid4()),
            "--test-collection-id",
            str(uuid4()),
        ],
    )

    def incomplete(*_args):
        raise GraphContinuation("More chunks remain.")

    monkeypatch.setattr(graph_build, "qualify_ontology", incomplete)
    with pytest.raises(GraphContinuation):
        graph_build.main()
    assert not output.exists()


def test_ontology_qualification_penalizes_wrong_types_and_unsupported_relations():
    gold = OntologyGold(
        classes=("Person", "Team"),
        relations=(
            ("leads", "Person", "Team"),
            ("joins", "Person", "Team"),
            ("runs", "Person", "Team"),
        ),
    )
    result = evaluate_ontology(example_schema(), gold, OntologyExtraction(()))
    assert result.relations.recall == pytest.approx(2 / 3)
    assert result.relations.precision == pytest.approx(2 / 3)
    assert result.relations.false_positives == 1


def test_heldout_fact_accepts_an_equivalent_name_and_records_provenance_separately():
    fact = OntologyFact(
        document_sha256="a" * 64,
        page_number=2,
        quote="Celeste leads Aurora",
        subject="Celeste",
        predicate="leads",
        object_name="Aurora",
        subject_type="Person",
        object_type="Team",
    )
    gold = OntologyGold(classes=("Person", "Team"), facts=(fact,))
    observation = fact.model_copy(
        update={
            "quote": "The report says Celeste leads Aurora in 2026.",
            "subject": "C. Rossi",
            "subject_aliases": ("Celeste",),
        }
    )
    result = evaluate_ontology(
        example_schema(), gold, OntologyExtraction((observation,), 1)
    )
    assert result.heldout_facts.true_positives == 1
    assert result.invalid_evidence == 1
    wrong_page = observation.model_copy(update={"page_number": 3})
    result = evaluate_ontology(
        example_schema(), gold, OntologyExtraction((wrong_page,))
    )
    assert result.heldout_facts.true_positives == 0


def test_ontology_holdout_is_never_passed_to_proposal():
    shared = "a" * 64
    with pytest.raises(ValueError, match="disjoint"):
        verify_ontology_holdout({shared: "first"}, {shared: "second"})
    with pytest.raises(ValueError, match="disjoint"):
        verify_ontology_holdout({shared: "first"}, {"b" * 64: "first"})
    verify_ontology_holdout({shared: "first"}, {"b" * 64: "second"})


def test_candidate_shapes_reject_reversed_types_and_absent_evidence():
    pyshacl = pytest.importorskip("pyshacl")
    schema = example_schema()
    collection_id = uuid4()
    vocab = DomainVocabulary(schema, collection_id)
    person, team, statement = map(
        URIRef, ("urn:test:person", "urn:test:team", "urn:test:statement")
    )
    graph = Graph()
    graph.add((person, RDF.type, vocab.class_uri("Person")))
    graph.add((team, RDF.type, vocab.class_uri("Team")))
    graph.add((statement, RDF.type, KG.Relation))
    graph.add((statement, RDF.subject, team))
    graph.add((statement, RDF.predicate, vocab.predicate_uri("leads")))
    graph.add((statement, RDF.object, person))
    shapes = build_candidate_shapes(schema, collection_id)
    assert not pyshacl.validate(graph, shacl_graph=shapes)[0]
    graph.set((statement, RDF.subject, person))
    graph.set((statement, RDF.object, team))
    assert not pyshacl.validate(graph, shacl_graph=shapes)[0]
    evidence = URIRef("urn:test:evidence")
    graph.add((statement, KG.hasEvidence, evidence))
    graph.add((evidence, RDF.type, KG.Evidence))
    assert pyshacl.validate(graph, shacl_graph=shapes)[0]
