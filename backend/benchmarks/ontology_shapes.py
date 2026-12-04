# Le relazioni reificate sintetiche fanno variare la dimensione del grafo mantenendo
# costanti i vincoli SHACL da controllare.

"""Verify and time isolated pySHACL validation of synthetic reified relations."""

import argparse
import json
import os
import platform
from collections import Counter
from importlib.metadata import version
from statistics import median
from time import perf_counter
from uuid import UUID

from rdflib import RDF, RDFS, SH, BNode, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection

from app.knowledge_graph.domain_ontology import DomainVocabulary, compile_ontology
from app.knowledge_graph.rdf import Predicate
from app.models.ontology import OntologySchema
from benchmarks.reporting import nearest_rank

EX = Namespace("urn:ontology-eval:")
KG = Namespace("https://salvatoredigenua.github.io/agentic-rag-platform/kg/")

SHAPES = """
@prefix ex: <urn:ontology-eval:> .
@prefix kg: <https://salvatoredigenua.github.io/agentic-rag-platform/kg/> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix sh: <http://www.w3.org/ns/shacl#> .

ex:AssignmentShape a sh:NodeShape ;
    sh:targetClass kg:Relation ;
    sh:property [
        sh:path rdf:subject ; sh:minCount 1 ; sh:maxCount 1 ; sh:class ex:Person
    ] ;
    sh:property [
        sh:path rdf:predicate ; sh:minCount 1 ; sh:maxCount 1 ; sh:hasValue ex:worksFor
    ] ;
    sh:property [
        sh:path rdf:object ; sh:minCount 1 ; sh:maxCount 1 ; sh:class ex:Organization
    ] ;
    sh:property [
        sh:path kg:hasEvidence ; sh:minCount 1 ; sh:class kg:Evidence
    ] .
"""

CASES = ("base_types", "subclasses", "reversed_direction", "missing_provenance")
Violation = tuple[URIRef, URIRef, URIRef]


def build_candidate_shapes(schema: OntologySchema, collection_id: UUID) -> Graph:
    vocabulary = DomainVocabulary(schema, collection_id)
    graph = Graph().parse(data=compile_ontology(schema, collection_id), format="turtle")
    root = BNode()
    graph.add((root, RDF.type, SH.NodeShape))
    graph.add((root, SH.targetClass, KG.Relation))
    for path in (RDF.subject, RDF.predicate, RDF.object, KG.hasEvidence):
        constraint = BNode()
        graph.add((root, SH.property, constraint))
        graph.add((constraint, SH.path, path))
        graph.add((constraint, SH.minCount, Literal(1)))
        if path == KG.hasEvidence:
            graph.add((constraint, SH["class"], KG.Evidence))
        else:
            graph.add((constraint, SH.maxCount, Literal(1)))

    definitions = [(item.id, item.domain, item.range) for item in schema.relations]
    definitions.extend(
        (
            predicate.value,
            "Entity",
            "Concept" if predicate.value == "hasConcept" else "Entity",
        )
        for predicate in Predicate
    )
    graph.add((KG.Concept, RDFS.subClassOf, KG.Entity))
    for item in schema.classes:
        if item.parent_id is None:
            graph.add((vocabulary.class_uri(item.id), RDFS.subClassOf, KG.Entity))
    alternatives = []
    for predicate, domain, range_ in definitions:
        condition = BNode()
        alternatives.append(condition)
        for path, operator, value in (
            (RDF.predicate, SH.hasValue, vocabulary.predicate_uri(predicate)),
            (RDF.subject, SH["class"], vocabulary.class_uri(domain)),
            (RDF.object, SH["class"], vocabulary.class_uri(range_)),
        ):
            property_shape = BNode()
            graph.add((condition, SH.property, property_shape))
            graph.add((property_shape, SH.path, path))
            graph.add((property_shape, operator, value))
    entries = BNode()
    Collection(graph, entries, alternatives)
    graph.add((root, SH["or"], entries))
    return graph


def validate_candidate_graph(
    graph: Graph, shapes: Graph
) -> tuple[bool, dict[str, int]]:
    from pyshacl import validate

    hierarchy = Graph()
    for triple in shapes.triples((None, RDFS.subClassOf, None)):
        hierarchy.add(triple)
    conforms, report, _ = validate(
        graph + hierarchy, shacl_graph=shapes, inference="none"
    )
    counts = Counter(
        str(report.value(result, SH.sourceConstraintComponent)).rsplit("#", 1)[-1]
        for result in report.subjects(RDF.type, SH.ValidationResult)
    )
    return bool(conforms), dict(counts)


def build_fixture(
    count: int,
) -> tuple[Graph, dict[str, int], set[Violation]]:
    graph = Graph()
    graph.add((EX.Engineer, RDFS.subClassOf, EX.Person))
    graph.add((EX.Laboratory, RDFS.subClassOf, EX.Organization))
    graph.add((EX.worksFor, RDFS.domain, EX.Person))
    graph.add((EX.worksFor, RDFS.range, EX.Organization))
    case_counts: Counter[str] = Counter()
    expected = set()
    for index in range(count):
        case = CASES[index % len(CASES)]
        case_counts[case] += 1
        person, employer = EX[f"person-{index}"], EX[f"employer-{index}"]
        statement, evidence = EX[f"statement-{index}"], EX[f"evidence-{index}"]
        person_type, employer_type = (
            (EX.Engineer, EX.Laboratory)
            if case == "subclasses"
            else (EX.Person, EX.Organization)
        )
        graph.add((person, RDF.type, person_type))
        graph.add((employer, RDF.type, employer_type))

        subject, object_ = person, employer
        if case == "reversed_direction":
            subject, object_ = employer, person
            expected.add((statement, RDF.subject, SH.ClassConstraintComponent))
            expected.add((statement, RDF.object, SH.ClassConstraintComponent))
        graph.add((subject, EX.worksFor, object_))
        graph.add((statement, RDF.type, KG.Relation))
        graph.add((statement, RDF.subject, subject))
        graph.add((statement, RDF.predicate, EX.worksFor))
        graph.add((statement, RDF.object, object_))

        if case == "missing_provenance":
            expected.add((statement, KG.hasEvidence, SH.MinCountConstraintComponent))
        else:
            graph.add((statement, KG.hasEvidence, evidence))
            graph.add((evidence, RDF.type, KG.Evidence))

    return graph, dict(case_counts), expected


def measure(count: int, repetitions: int) -> dict:
    from pyshacl import validate

    data, case_counts, expected = build_fixture(count)
    shapes = Graph().parse(data=SHAPES, format="turtle")
    samples = []
    for run in range(repetitions + 1):
        start = perf_counter()
        conforms, report, _ = validate(data, shacl_graph=shapes, inference="none")
        elapsed_ms = (perf_counter() - start) * 1_000
        violations = [
            (
                report.value(result, SH.focusNode),
                report.value(result, SH.resultPath),
                report.value(result, SH.sourceConstraintComponent),
            )
            for result in report.subjects(RDF.type, SH.ValidationResult)
        ]
        if (
            conforms != (not expected)
            or len(violations) != len(expected)
            or set(violations) != expected
        ):
            raise RuntimeError(f"Unexpected SHACL validation report on run {run}")
        if run:
            samples.append(elapsed_ms)
    return {
        "statements": count,
        "triples": len(data),
        "case_counts": case_counts,
        "accepted": count - len({focus for focus, _, _ in expected}),
        "rejected": len({focus for focus, _, _ in expected}),
        "verified_violations": len(expected),
        "validation_median_ms": round(median(samples), 3),
        "validation_p95_ms": round(nearest_rank(samples), 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", default=[150, 1500])
    parser.add_argument("--runs", type=int, default=20)
    args = parser.parse_args()
    if args.runs < 1 or any(size < len(CASES) for size in args.sizes):
        parser.error("Use at least one measured run and four statements per fixture")

    print(
        json.dumps(
            {
                "pyshacl": version("pyshacl"),
                "rdflib": version("rdflib"),
                "python": platform.python_version(),
                "platform": platform.platform(),
                "processor": platform.processor(),
                "logical_cpus": os.cpu_count(),
                "inference": "none",
                "warmups_per_size": 1,
                "runs_per_size": args.runs,
                "results": [measure(size, args.runs) for size in args.sizes],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
