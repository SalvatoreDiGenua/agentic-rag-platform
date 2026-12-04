# I candidati sintetici saturano il limite di ricerca e includono omonimi per
# controllare che la corrispondenza approssimata conservi l'identità delle entità.

"""Candidate recall under saturation; fuzzy matches never become documentary seeds."""

import pytest
from rdflib import RDFS, Graph, Literal, URIRef

from app.knowledge_graph.graph_retrieval import GraphRetrieval
from app.knowledge_graph.rdf import KG


def retrieval(monkeypatch, targets):
    graph = Graph()
    for uri, labels in [
        *(
            (f"urn:noise:{index:03}", [f"unrelated constant {index}"])
            for index in range(70)
        ),
        *targets,
    ]:
        entity = URIRef(uri)
        graph.add((entity, KG.hasEvidence, URIRef(uri + ":evidence")))
        for label in labels:
            graph.add((entity, RDFS.label, Literal(label)))
    service = GraphRetrieval(None, max_bytes=100_000, hops=2)
    monkeypatch.setattr(service, "_snapshot", lambda: (graph, None))
    return service


@pytest.mark.parametrize(
    ("query", "labels", "literal"),
    [
        ("attenzion", ["attenzione"], False),
        ("transformr", ["transformer", "trasformatore"], False),
        ("providers", ["provider"], False),
        ("cosa significa IA", ["IA", "intelligenza artificiale"], True),
        ("C++", ["C++"], True),
    ],
)
def test_expected_candidate_survives_the_64_entity_cap(
    monkeypatch, query, labels, literal
):
    uri = "urn:target:expected"
    service = retrieval(monkeypatch, [(uri, labels)])
    candidates = service.candidate_entities(query)
    assert len(candidates) == 64
    assert candidates[0].uri == uri
    assert service.resolve_seed_ids(query) == ((uri,) if literal else ())


def test_fuzzy_ranking_preserves_distinct_homonym_identifiers(monkeypatch):
    uris = {"urn:target:river_bank", "urn:target:financial_bank"}
    service = retrieval(monkeypatch, [(uri, ["bank"]) for uri in uris])
    candidates = service.candidate_entities("banks")
    assert {candidate.uri for candidate in candidates[:2]} == uris
    assert service.resolve_seed_ids("banks") == ()
