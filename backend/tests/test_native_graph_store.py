from uuid import uuid4

from rdflib import RDF, Graph, Literal, URIRef

from app.knowledge_graph.graph_retrieval import search_evidence
from app.knowledge_graph.rdf import (
    Entity,
    Evidence,
    Fact,
    Predicate,
    build_document_graph,
)
from app.models.document import DocumentSourceSpan


def test_native_store_preserves_ordered_document_evidence_without_python_sparql(
    monkeypatch,
):
    document, chunk, page = uuid4(), uuid4(), uuid4()
    quote = "Il freno è parte della bicicletta."
    fact = Fact(Entity("freno"), Predicate.PART_OF, Entity("bicicletta"))
    source = Evidence(
        document,
        chunk,
        DocumentSourceSpan(
            page_id=page,
            page_number=2,
            start_offset=7,
            end_offset=7 + len(quote),
            text=quote,
        ),
    )
    asserted = build_document_graph(document, [(fact, source)])
    expected = search_evidence(asserted, "parti della bicicletta", hops=2)
    native = Graph(store="Oxigraph").parse(
        data=asserted.serialize(format="turtle"), format="turtle"
    )

    def reject_python_evaluation(*args, **kwargs):
        raise AssertionError("native store silently fell back to Python SPARQL")

    monkeypatch.setattr(
        "rdflib.plugins.sparql.processor.SPARQLProcessor.query",
        reject_python_evaluation,
    )
    assert search_evidence(native, "parti della bicicletta", hops=2) == expected
    assert expected and expected[0].chunk_id == chunk
    assert expected[0].span.text == quote
    assert expected[0].span.start_offset == 7


def test_native_store_keeps_graphs_isolated_and_preserves_unicode():
    first, second = Graph(store="Oxigraph"), Graph(store="Oxigraph")
    term = URIRef("urn:entity")
    first.add((term, RDF.value, Literal("é—漢字")))
    assert not second
    assert [str(value) for value in first.objects(term, RDF.value)] == ["é—漢字"]
