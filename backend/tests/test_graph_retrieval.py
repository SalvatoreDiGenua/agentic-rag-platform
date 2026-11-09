from uuid import uuid4

from app.knowledge_graph.graph_retrieval import search_evidence
from app.knowledge_graph.rdf import (
    Entity,
    Evidence,
    Fact,
    Predicate,
    build_document_graph,
)
from app.models.document import DocumentSourceSpan


def test_graph_query_follows_two_hops_and_keeps_documentary_premises():
    doc, page = uuid4(), uuid4()
    bike, brake, pad = map(Entity, ("Bicycle", "Brake", "Pad"))
    first, second = uuid4(), uuid4()
    facts = []
    for fact, chunk, quote in [
        (
            Fact(brake, Predicate.PART_OF, bike),
            first,
            "The brake is part of the bicycle.",
        ),
        (Fact(pad, Predicate.PART_OF, brake), second, "The pad is part of the brake."),
    ]:
        facts.append(
            (
                fact,
                Evidence(
                    doc,
                    chunk,
                    DocumentSourceSpan(
                        page_id=page,
                        page_number=1,
                        start_offset=0,
                        end_offset=len(quote),
                        text=quote,
                    ),
                ),
            )
        )
    graph = build_document_graph(doc, facts)
    query = "What parts does the Bicycle have?"

    assert [hit.chunk_id for hit in search_evidence(graph, query, hops=1)] == [first]
    assert [hit.chunk_id for hit in search_evidence(graph, query, hops=2)] == [
        first,
        second,
    ]
    assert not search_evidence(graph, "What about a tricycle?", hops=2)


def test_directional_predicate_hint_prefers_assertion_supporting_owl_inverse():
    doc, page = uuid4(), uuid4()
    bike, brake, factory = map(Entity, ("Bicycle", "Brake", "Factory"))
    facts = []
    for fact, quote in [
        (Fact(bike, Predicate.PART_OF, factory), "The bicycle is part of the factory."),
        (Fact(brake, Predicate.PART_OF, bike), "The brake is part of the bicycle."),
    ]:
        facts.append(
            (
                fact,
                Evidence(
                    doc,
                    uuid4(),
                    DocumentSourceSpan(
                        page_id=page,
                        page_number=1,
                        start_offset=0,
                        end_offset=len(quote),
                        text=quote,
                    ),
                ),
            )
        )
    graph = build_document_graph(doc, facts)

    assert (
        search_evidence(graph, "What parts does the Bicycle have?", hops=1)[0].chunk_id
        == facts[1][1].chunk_id
    )
