# Le misure partono dopo aver verificato l'equivalenza su input fissi, sia per le prove
# restituite da SPARQL sia per la soglia del confronto testuale.

"""Deterministic, network-free comparison of migrated query/matching engines."""

import json
from difflib import SequenceMatcher
from statistics import median
from time import perf_counter
from unittest.mock import patch
from uuid import UUID

from rapidfuzz.fuzz import ratio
from rdflib import Graph
from rdflib.plugins.sparql import prepareQuery

import app.knowledge_graph.graph_retrieval as retrieval_module
from app.knowledge_graph.graph_retrieval import search_evidence
from app.knowledge_graph.rdf import (
    Entity,
    Evidence,
    Fact,
    Predicate,
    build_document_graph,
)
from app.models.document import DocumentSourceSpan


def measure(call, runs=5):
    call()
    samples = []
    for _ in range(runs):
        start = perf_counter()
        call()
        samples.append(perf_counter() - start)
    return {
        "median_seconds": median(samples),
        "max_seconds": max(samples),
        "runs": runs,
    }


def main():
    document, page = UUID(int=1), UUID(int=2)
    facts = []
    for index in range(150):
        quote = f"Component {index} is part of Vehicle {index}."
        fact = Fact(
            Entity(f"Component {index}"), Predicate.PART_OF, Entity(f"Vehicle {index}")
        )
        evidence = Evidence(
            document,
            UUID(int=index + 10),
            DocumentSourceSpan(
                page_id=page,
                page_number=1,
                start_offset=0,
                end_offset=len(quote),
                text=quote,
            ),
        )
        facts.append((fact, evidence))
    graph = build_document_graph(document, facts)
    native = Graph(store="Oxigraph").parse(
        data=graph.serialize(format="turtle"), format="turtle"
    )
    query = "Which parts does Vehicle 149 have?"
    assert search_evidence(graph, query) == search_evidence(native, query)
    pairs = [
        ("attenzione", "attenzion"),
        ("transformer", "transformers"),
        ("provider", "providers"),
        ("schema", "schematic"),
        ("liability", "liberty"),
    ]
    old_scores = [
        SequenceMatcher(None, left, right, autojunk=False).ratio()
        for left, right in pairs
    ]
    new_scores = [
        ratio(left, right, processor=None, score_cutoff=85) / 100
        for left, right in pairs
    ]
    expected = [True, True, True, False, False]
    assert [score >= 0.85 for score in old_scores] == expected
    assert [score >= 0.85 for score in new_scores] == expected
    adjacent = prepareQuery(retrieval_module._ADJACENT)
    sources = prepareQuery(retrieval_module._SOURCES)

    def previous_python_engine():
        with (
            patch.object(retrieval_module, "_ADJACENT", adjacent),
            patch.object(retrieval_module, "_SOURCES", sources),
        ):
            return search_evidence(graph, query)

    assert previous_python_engine() == search_evidence(native, query)
    report = {
        "fixture": {
            "facts": len(facts),
            "triples": len(graph),
            "query_evidence_equivalent": True,
        },
        "rdf_python_prepared": measure(previous_python_engine),
        "rdf_native": measure(lambda: search_evidence(native, query)),
        "difflib": measure(
            lambda: [
                SequenceMatcher(None, a, b, autojunk=False).ratio()
                for _ in range(1000)
                for a, b in pairs
            ]
        ),
        "rapidfuzz": measure(
            lambda: [
                ratio(a, b, processor=None, score_cutoff=85) / 100
                for _ in range(1000)
                for a, b in pairs
            ]
        ),
        "matching_cases": [
            {"left": a, "right": b, "old": old, "new": new, "accepted": want}
            for (a, b), old, new, want in zip(
                pairs, old_scores, new_scores, expected, strict=True
            )
        ],
        "limits": "Synthetic bounded comparison; no corpus-quality or p95 statistical claim.",
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
