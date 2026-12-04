# Le relazioni reificate sintetiche fanno variare la dimensione del grafo mantenendo
# costanti i vincoli SHACL da controllare.

"""Verify and time isolated pySHACL validation of synthetic reified relations."""

import argparse
import json
import os
import platform
from collections import Counter
from importlib.metadata import version
from math import ceil
from statistics import median
from time import perf_counter

from pyshacl import validate
from rdflib import RDF, RDFS, SH, Graph, Namespace, URIRef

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
    samples.sort()
    return {
        "statements": count,
        "triples": len(data),
        "case_counts": case_counts,
        "accepted": count - len({focus for focus, _, _ in expected}),
        "rejected": len({focus for focus, _, _ in expected}),
        "verified_violations": len(expected),
        "validation_median_ms": round(median(samples), 3),
        "validation_p95_ms": round(samples[ceil(0.95 * repetitions) - 1], 3),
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
