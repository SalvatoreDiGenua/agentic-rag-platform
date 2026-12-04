# L'estrazione accetta prove solo se riferite agli intervalli originali del PDF. I casi
# storici fissano il comportamento quando mancano gli span.

import json
from threading import Barrier
from types import SimpleNamespace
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
            {
                "subject": "brake",
                "predicate": "hasConcept",
                "object": "bicycle",
                "quote": quote,
            },
        ],
    }
    model.invoke.return_value["entities"][1]["kind"] = "Entity"

    extractor = KnowledgeExtractor(model)
    graph = extractor.extract(document_id, [page], [chunk])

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
    assert extractor.counts.model_calls == 1
    assert extractor.counts.missing_quote == 1
    assert extractor.counts.unresolved_entity == 1
    assert extractor.counts.incompatible_relation == 1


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


def test_identical_extraction_inputs_reuse_one_call_with_distinct_page_evidence():
    document = uuid4()
    collection = uuid4()
    quote = "A brake is part of a bicycle."
    pages = [
        DocumentPage(document_id=document, page_number=i + 1, text="x" * i + quote)
        for i in range(5)
    ]
    chunks = [
        DocumentChunk(
            id=uuid4(), page_id=page.id, chunk_index=0, text=quote, embedding=None
        )
        for page in pages
    ]
    extraction = {
        "entities": [
            {"id": "brake", "name": "brake", "kind": "Concept", "quote": quote},
            {"id": "bike", "name": "bicycle", "kind": "Concept", "quote": quote},
        ],
        "relations": [
            {
                "subject": "brake",
                "predicate": "partOf",
                "object": "bike",
                "quote": quote,
            }
        ],
    }
    model = Mock()
    model.invoke.return_value = {
        "raw": SimpleNamespace(
            usage_metadata={"input_tokens": 23, "output_tokens": 17}
        ),
        "parsed": extraction,
        "parsing_error": None,
    }
    extractor = KnowledgeExtractor(
        model, max_concurrency=2, reuse_identical_inputs=True
    ).for_collection(collection, None)
    usage_by_chunk = {}
    extractor.on_validated = lambda chunk, payload, usage: usage_by_chunk.update(
        {chunk: usage}
    )
    graph = extractor.extract(document, pages, chunks)

    assert extractor.counts.model_calls == 1
    assert extractor.token_usage == (23, 17)
    assert usage_by_chunk == {chunks[0].id: (23, 17)} | {
        chunk.id: None for chunk in chunks[1:]
    }
    (statement,) = graph.subjects(RDF.type, KG.Relation)
    assert {
        (
            graph.value(source, KG.sourcePage),
            graph.value(source, KG.sourceChunk),
            graph.value(source, KG.startOffset).toPython(),
        )
        for source in graph.objects(statement, KG.hasEvidence)
    } == {
        (KG[f"page/{page.id}"], KG[f"chunk/{chunk.id}"], offset)
        for offset, (page, chunk) in enumerate(zip(pages, chunks, strict=True))
    }
    model.reset_mock()
    baseline = KnowledgeExtractor(model, max_concurrency=2).for_collection(
        collection, None
    )
    baseline_graph = baseline.extract(document, pages, chunks)
    assert baseline.counts.model_calls == 5
    assert baseline.token_usage == (115, 85)
    assert set(baseline_graph) == set(graph)


@pytest.mark.parametrize("expand_connectors", [False, True])
def test_distinct_italian_expansions_keep_their_assertions_and_stable_uris(
    expand_connectors,
):
    document = uuid4()
    collection = uuid4()
    long_names = [
        "responsabile della protezione dei dati",
        "registro delle politiche documentali",
    ]
    objects = ["dati personali", "direttive"]
    pages = [
        DocumentPage(
            document_id=document,
            page_number=i,
            text=f"Il {name} (RPD) usa {object_}.",
        )
        for i, (name, object_) in enumerate(zip(long_names, objects, strict=True), 1)
    ]
    chunks = [
        DocumentChunk(
            id=uuid4(), page_id=page.id, chunk_index=0, text=page.text, embedding=None
        )
        for page in pages
    ]

    def extraction_for(name, object_, page, *, subject):
        return {
            "entities": [
                {"id": identifier, "name": label, "kind": "Concept", "quote": page.text}
                for identifier, label in [
                    ("long", name),
                    ("short", "RPD"),
                    ("object", object_),
                ]
            ],
            "relations": [
                {
                    "subject": subject,
                    "predicate": "uses",
                    "object": "object",
                    "quote": page.text,
                }
            ],
        }

    extractor = KnowledgeExtractor(
        Mock(), expand_acronym_connectors=expand_connectors
    ).for_collection(collection, None)
    ground_truth = [
        extraction_for(name, object_, page, subject="long")
        for name, object_, page in zip(long_names, objects, pages, strict=True)
    ]
    extractor.extractor.invoke.side_effect = ground_truth
    previous_graph = extractor.extract(document, pages, chunks)
    ground_truth = [
        extraction_for(name, object_, page, subject="short")
        for name, object_, page in zip(long_names, objects, pages, strict=True)
    ]
    extractor.extractor.invoke.side_effect = ground_truth
    graph = extractor.extract(document, pages, chunks)

    owners = set(graph.subjects(RDFS.label, Literal("RPD")))
    if not expand_connectors:
        assert len(owners) == 1
        return
    assert len(owners) == 2
    for name, object_, page in zip(long_names, objects, pages, strict=True):
        (owner,) = graph.subjects(RDFS.label, Literal(name))
        assert owner in owners
        assert (owner, RDFS.label, Literal(name)) in previous_graph
        (statement,) = graph.subjects(RDF.subject, owner)
        assert (statement, RDF.subject, owner) in previous_graph
        assert graph.value(graph.value(statement, RDF.object), RDFS.label) == Literal(
            object_
        )
        (source,) = graph.objects(statement, KG.hasEvidence)
        assert graph.value(source, KG.sourcePage) == KG[f"page/{page.id}"]
