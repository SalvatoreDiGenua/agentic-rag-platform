# Gli stessi fatti alimentano motori diversi. I controlli riguardano equivalenza delle
# prove, isolamento dei grafi e riuso sicuro delle istanze in cache.

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from rdflib import RDF, Graph, Literal, URIRef
from sqlalchemy import create_engine

from app.knowledge_graph.graph_retrieval import search_evidence
from app.knowledge_graph.rdf import (
    Entity,
    Evidence,
    Fact,
    Predicate,
    build_document_graph,
)
from app.knowledge_graph.repository import _ScopedCorpusCache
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


def test_scoped_cache_rejects_partially_parsed_publication():
    cache = _ScopedCorpusCache()
    engine, collection, document = create_engine("sqlite://"), uuid4(), uuid4()
    first = ((document, '<urn:current> <urn:value> "present" .'),)
    graph, _ = cache.load(engine, collection, "1", None, first)
    malformed = (
        (document, '<urn:broken> <urn:value> "partial" .'),
        (uuid4(), "<urn:broken> <urn:value> .\n"),
    )

    def load_broken(_):
        with pytest.raises(SyntaxError):
            cache.load(engine, collection, "1", None, malformed)

    with ThreadPoolExecutor(max_workers=2) as readers:
        list(readers.map(load_broken, range(2)))
    assert cache.load(engine, collection, "1", None, first)[0] is graph
    assert (URIRef("urn:broken"), None, None) not in graph


def test_scoped_cache_distinguishes_engines_and_keeps_referenced_evicted_graphs():
    cache = _ScopedCorpusCache()
    first_engine, other_engine = [create_engine("sqlite://") for _ in range(2)]
    first_collection, other_collection, document = uuid4(), uuid4(), uuid4()
    sources = ((document, '<urn:database> <urn:value> "first" .'),)
    first, _ = cache.load(first_engine, first_collection, "1", None, sources)
    second, _ = cache.load(first_engine, other_collection, "1", None, sources)
    assert cache.load(first_engine, first_collection, "1", None, sources)[0] is first
    third, _ = cache.load(other_engine, first_collection, "1", None, sources)
    assert third is not first
    assert cache.load(first_engine, first_collection, "1", None, sources)[0] is first
    assert (
        cache.load(first_engine, other_collection, "1", None, sources)[0] is not second
    )
    assert (URIRef("urn:database"), None, None) in second


def test_scoped_cache_keys_on_ontology_contents_and_version():
    cache = _ScopedCorpusCache()
    engine, collection, document = create_engine("sqlite://"), uuid4(), uuid4()
    sources = ((document, '<urn:database> <urn:value> "first" .'),)
    original = '<urn:ontology> <urn:value> "before" .'
    modified = '<urn:ontology> <urn:value> "change" .'
    first, _ = cache.load(engine, collection, "9", original, sources)
    second, _ = cache.load(engine, collection, "9", modified, sources)
    third, _ = cache.load(engine, collection, "A", modified, sources)
    assert first is not second and second is not third
    ontology, predicate = URIRef("urn:ontology"), URIRef("urn:value")
    assert [str(value) for value in first.objects(ontology, predicate)] == ["before"]
    assert [str(value) for value in third.objects(ontology, predicate)] == ["change"]
