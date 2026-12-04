# Le prove distinguono le relazioni inferite dalle affermazioni con una fonte
# documentale e verificano come si conservano le fonti in un round trip RDF.

from uuid import uuid4

from rdflib import OWL, RDF, RDFS, Graph, Literal
from rdflib.compare import isomorphic

from app.knowledge_graph.rdf import (
    KG,
    ONTOLOGY_VERSION,
    Entity,
    Evidence,
    Fact,
    Predicate,
    build_document_graph,
    infer,
    load_ontology,
)
from app.models.document import DocumentSourceSpan


def make_evidence(document_id, text, *, page_number=1):
    return Evidence(
        document_id=document_id,
        chunk_id=uuid4(),
        span=DocumentSourceSpan(
            page_id=uuid4(),
            page_number=page_number,
            start_offset=3,
            end_offset=3 + len(text),
            text=text,
        ),
    )


def test_ontology_has_version_and_semantic_rules():
    ontology = load_ontology()
    assert (KG.ontology, OWL.versionInfo, Literal(ONTOLOGY_VERSION)) in ontology
    assert (KG.Concept, RDFS.subClassOf, KG.Entity) in ontology
    assert (KG.hasPart, OWL.inverseOf, KG.partOf) in ontology


def test_roundtrip_keeps_all_sources_of_the_same_assertion():
    document_id = uuid4()
    first = make_evidence(document_id, "A brake is part of a bicycle.")
    second = make_evidence(
        document_id, "The brake is part of the bicycle.", page_number=2
    )
    fact = Fact(Entity("Brake"), Predicate.PART_OF, Entity("Bicycle"))

    graph = build_document_graph(
        document_id, [(fact, first), (fact, first), (fact, second)]
    )
    restored = Graph().parse(data=graph.serialize(format="turtle"), format="turtle")

    assert isomorphic(graph, restored)
    (statement,) = restored.subjects(RDF.type, KG.Relation)
    rows = restored.query(
        """
        SELECT ?chunk ?page ?quote WHERE {
            ?statement kg:hasEvidence ?evidence .
            ?evidence kg:sourceChunk ?chunk ; kg:sourcePage ?page ; kg:quote ?quote .
        }
        """,
        initNs={"kg": KG},
        initBindings={"statement": statement},
    )
    assert {(row.chunk, row.page, str(row.quote)) for row in rows} == {
        (evidence.chunk_uri, evidence.page_uri, evidence.span.text)
        for evidence in (first, second)
    }


def test_owl_rl_infers_inverse_and_type_without_adding_documentary_evidence():
    document_id = uuid4()
    fact = Fact(Entity("Brake", "Concept"), Predicate.PART_OF, Entity("Bicycle"))
    evidence = make_evidence(document_id, "A brake is part of a bicycle.")
    asserted = build_document_graph(document_id, [(fact, evidence)])
    inferred = infer(asserted)

    inverse = (fact.object.uri, KG.hasPart, fact.subject.uri)
    assert inverse in inferred
    assert inverse not in asserted
    assert (fact.subject.uri, RDF.type, KG.Entity) in inferred
    assert not list(inferred.triples((None, KG.hasEvidence, None)))


def test_entity_uri_normalizes_case_and_spacing_but_preserves_type_and_scope():
    first_doc, second_doc = uuid4(), uuid4()
    assert Entity(" Brake   System ").uri == Entity("brake system").uri
    assert Entity("Brake", "Concept").uri != Entity("Brake").uri
    assert (
        Entity("Spring", scope=first_doc).uri != Entity("Spring", scope=second_doc).uri
    )


def test_union_keeps_independent_documents_supporting_a_shared_fact():
    first_doc, second_doc = uuid4(), uuid4()
    first = make_evidence(first_doc, "A brake is part of a bicycle.")
    second = make_evidence(second_doc, "The brake is part of the bicycle.")
    fact = Fact(Entity("Brake"), Predicate.PART_OF, Entity("Bicycle"))

    first_graph = build_document_graph(first_doc, [(fact, first)])
    second_graph = build_document_graph(second_doc, [(fact, second)])
    combined = first_graph + second_graph

    assert list(combined.subjects(RDF.type, KG.Relation)) == [fact.uri]
    assert set(combined.objects(fact.uri, KG.hasEvidence)) == {first.uri, second.uri}
