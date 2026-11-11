import json
from threading import Barrier
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from rdflib import RDF, RDFS, Literal

from app.knowledge_graph.extraction import KnowledgeExtractor
from app.knowledge_graph.rdf import KG
from app.models.document import DocumentChunk, DocumentPage, DocumentSourceSpan


def test_extracts_grounded_entities_and_relations_from_persisted_spans():
    document_id = uuid4()
    quote = "The brake is part of the bicycle."
    page = DocumentPage(document_id=document_id, page_number=2, text=f"1. {quote}")
    chunk = DocumentChunk(
        id=uuid4(),
        page_id=page.id,
        chunk_index=0,
        text=quote,
        embedding=None,
        source_spans=[
            DocumentSourceSpan(
                page_id=page.id,
                page_number=2,
                start_offset=3,
                end_offset=len(page.text),
                text=quote,
            )
        ],
    )
    model = Mock()
    model.invoke.return_value = {
        "entities": [
            {"id": "brake", "name": "Brake", "kind": "Concept", "quote": quote},
            {"id": "bicycle", "name": "Bicycle", "kind": "Concept", "quote": quote},
            {"id": "unseen", "name": "Unicycle", "kind": "Concept", "quote": quote},
        ],
        "relations": [
            {
                "subject": "brake",
                "predicate": "partOf",
                "object": "bicycle",
                "quote": quote,
            },
            {
                "subject": "brake",
                "predicate": "uses",
                "object": "bicycle",
                "quote": "Made up.",
            },
            {
                "subject": "unseen",
                "predicate": "partOf",
                "object": "bicycle",
                "quote": quote,
            },
        ],
    }

    graph = KnowledgeExtractor(model).extract(document_id, [page], [chunk])

    (statement,) = graph.subjects(RDF.type, KG.Relation)
    assert graph.value(statement, RDF.predicate) == KG.partOf
    assert set(graph.objects(None, RDFS.label)) == {
        Literal("Brake"),
        Literal("Bicycle"),
    }
    source = graph.value(statement, KG.hasEvidence)
    assert graph.value(source, KG.sourcePage) == KG[f"page/{page.id}"]
    assert graph.value(source, KG.sourceChunk) == KG[f"chunk/{chunk.id}"]
    assert graph.value(source, KG.startOffset) == Literal(3)


def test_rejects_uncontrolled_predicate_and_handles_legacy_chunk():
    document_id = uuid4()
    quote = "A brake is part of a bicycle."
    page = DocumentPage(document_id=document_id, page_number=1, text=f"Header. {quote}")
    chunk = DocumentChunk(
        id=uuid4(),
        page_id=page.id,
        chunk_index=0,
        text=quote,
        embedding=None,
    )
    model = Mock()
    model.invoke.return_value = {
        "entities": [],
        "relations": [
            {
                "subject": "brake",
                "predicate": "madeUp",
                "object": "bike",
                "quote": quote,
            },
        ],
    }
    with pytest.raises(ValidationError, match="madeUp"):
        KnowledgeExtractor(model).extract(document_id, [page], [chunk])
    model.invoke.assert_called_once()


def test_does_not_send_a_span_that_disagrees_with_the_original_page():
    document_id = uuid4()
    page = DocumentPage(document_id=document_id, page_number=1, text="Original")
    chunk = DocumentChunk(
        id=uuid4(),
        page_id=page.id,
        chunk_index=0,
        text="Modified",
        embedding=None,
        source_spans=[
            DocumentSourceSpan(
                page_id=page.id,
                page_number=1,
                start_offset=0,
                end_offset=8,
                text="Modified",
            )
        ],
    )
    model = Mock()
    graph = KnowledgeExtractor(model).extract(document_id, [page], [chunk])
    assert len(graph) == 1
    model.invoke.assert_not_called()


def test_declared_acronym_links_to_its_unambiguous_typed_expansion():
    document_id = uuid4()
    quote = "A Large Language Model (LLM) uses an Attention Mechanism."
    page = DocumentPage(document_id=document_id, page_number=1, text=quote)
    chunk = DocumentChunk(
        id=uuid4(),
        page_id=page.id,
        chunk_index=0,
        text=quote,
        embedding=None,
    )
    model = Mock()
    model.invoke.return_value = {
        "entities": [
            {
                "id": "full",
                "name": "Large Language Model",
                "kind": "Concept",
                "quote": quote,
            },
            {"id": "short", "name": "LLM", "kind": "Concept", "quote": quote},
            {
                "id": "attention",
                "name": "Attention Mechanism",
                "kind": "Concept",
                "quote": quote,
            },
        ],
        "relations": [
            {
                "subject": "short",
                "predicate": "uses",
                "object": "attention",
                "quote": quote,
            }
        ],
    }
    graph = KnowledgeExtractor(model).extract(document_id, [page], [chunk])
    (subject,) = graph.subjects(RDFS.label, Literal("LLM"))
    assert (subject, RDFS.label, Literal("Large Language Model")) in graph
    assert list(graph.objects(subject, KG.uses))


def test_parallel_extraction_preserves_the_source_of_each_response():
    document_id = uuid4()
    pages = [
        DocumentPage(
            document_id=document_id, page_number=index, text=f"Concept {index}."
        )
        for index in range(1, 4)
    ]
    chunks = [
        DocumentChunk(
            id=uuid4(), page_id=page.id, chunk_index=0, text=page.text, embedding=None
        )
        for page in pages
    ]
    barrier = Barrier(3, timeout=5)

    def extract(messages):
        (quote,) = json.loads(messages[-1][1])
        barrier.wait()
        return {
            "entities": [
                {
                    "id": "entity",
                    "name": quote.rstrip("."),
                    "kind": "Concept",
                    "quote": quote,
                }
            ],
            "relations": [],
        }

    model = Mock()
    model.invoke.side_effect = extract
    graph = KnowledgeExtractor(model, max_concurrency=3).extract(
        document_id, pages, chunks
    )

    for page, chunk in zip(pages, chunks, strict=True):
        (entity,) = graph.subjects(RDFS.label, Literal(page.text.rstrip(".")))
        evidence = graph.value(entity, KG.hasEvidence)
        assert graph.value(evidence, KG.sourceChunk) == KG[f"chunk/{chunk.id}"]
