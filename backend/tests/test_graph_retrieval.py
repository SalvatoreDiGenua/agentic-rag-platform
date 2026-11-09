from uuid import uuid4

from sqlalchemy import create_engine

from app.knowledge_graph.graph_retrieval import GraphRetrieval, search_evidence
from app.knowledge_graph.rdf import (
    Entity,
    Evidence,
    Fact,
    Predicate,
    build_document_graph,
)
from app.models.document import DocumentSourceSpan
from tests.helpers import make_chunk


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


def test_graph_recovers_documented_mentions_and_context_without_asserted_relations(
    monkeypatch,
):
    from app.knowledge_graph.repository import GraphRepository
    from app.repositories.document.postgres import PostgresDocumentRepository

    leaf = make_chunk("Masked self-attention prevents access to future tokens.")
    parent = make_chunk(
        f"The Transformer applies attention in the decoder. {leaf.text}",
        page_id=leaf.page_id,
    ).model_copy(update={"document_id": leaf.document_id})
    leaf = leaf.model_copy(update={"parent_id": parent.chunk_id})
    quote = "self-attention"
    evidence = Evidence(
        leaf.document_id,
        leaf.chunk_id,
        DocumentSourceSpan(
            page_id=leaf.page_id,
            page_number=5,
            start_offset=7,
            end_offset=7 + len(quote),
            text=quote,
        ),
    )
    distractor = make_chunk(
        "The Transformer mentions attention in its abstract."
    ).model_copy(update={"document_id": leaf.document_id})
    abstract = Evidence(
        distractor.document_id,
        distractor.chunk_id,
        DocumentSourceSpan(
            page_id=distractor.page_id,
            page_number=1,
            start_offset=4,
            end_offset=15,
            text="Transformer",
        ),
    )
    graph = build_document_graph(
        leaf.document_id,
        [],
        mentions=[
            (Entity("Masked self-attention"), evidence),
            (Entity("Transformer"), abstract),
        ],
    )
    indexed = {chunk.chunk_id: chunk for chunk in (leaf, distractor)}
    monkeypatch.setattr(GraphRepository, "load_corpus", lambda _, **kwargs: graph)
    monkeypatch.setattr(
        PostgresDocumentRepository,
        "get_retrieved_chunks",
        lambda _, ids: {
            chunk_id: indexed[chunk_id] for chunk_id in ids if chunk_id in indexed
        },
    )
    monkeypatch.setattr(
        PostgresDocumentRepository,
        "get_parent_chunks",
        lambda _, ids: {parent.chunk_id: parent} if parent.chunk_id in ids else {},
    )
    retrieval = GraphRetrieval(create_engine("sqlite://"), max_bytes=100_000, hops=2)

    chunks, status = retrieval.retrieve("Quale attenzione usa il Transformer?", 1)
    assert [chunk.chunk_id for chunk in chunks] == [parent.chunk_id]
    assert status == "entity_mentions"
    assert retrieval.retrieve("Quale tecnologia usa la blockchain?", 5) == (
        [],
        "no_graph_evidence",
    )
