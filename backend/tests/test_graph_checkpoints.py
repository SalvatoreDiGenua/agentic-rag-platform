from threading import Event
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest

from app.knowledge_graph.extraction import KnowledgeExtractor
from app.models.document import DocumentChunk, DocumentPage


def fixture_chunks(count=3):
    document = uuid4()
    pages = [
        DocumentPage(document_id=document, page_number=i + 1, text=f"Concept {i}.")
        for i in range(count)
    ]
    chunks = [
        DocumentChunk(
            id=uuid4(), page_id=p.id, chunk_index=0, text=p.text, embedding=None
        )
        for p in pages
    ]
    return document, pages, chunks


def test_slice_resume_never_replays_checkpointed_provider_calls():
    from app.knowledge_graph.checkpoints import GraphContinuation

    document, pages, chunks = fixture_chunks()
    cache = {}
    calls = []

    def invoke(messages):
        calls.append(messages[-1][1])
        return {"entities": [], "relations": []}

    extractor = KnowledgeExtractor(
        Mock(invoke=invoke),
        checkpoints=cache,
        on_validated=lambda chunk, result, usage: cache.update({chunk: result}),
        slice_seconds=10,
    )
    with (
        patch("app.knowledge_graph.extraction.monotonic", side_effect=[0, 0, 11]),
        pytest.raises(GraphContinuation),
    ):
        extractor.extract(document, pages, chunks)
    assert list(cache) == [chunks[0].id]
    extractor.extract(document, pages, chunks)
    assert len(calls) == 3


def test_checkpoint_is_schema_revalidated_and_never_sent_to_provider():
    from pydantic import ValidationError

    document, pages, chunks = fixture_chunks(1)
    model = Mock()
    extractor = KnowledgeExtractor(
        model,
        checkpoints={
            chunks[0].id: {"entities": [], "relations": [{"predicate": "invented"}]}
        },
    )
    with pytest.raises(ValidationError):
        extractor.extract(document, pages, chunks)
    model.invoke.assert_not_called()


def test_cooperative_stop_rejects_next_dispatch_and_checkpoint():
    from app.knowledge_graph.checkpoints import GraphWorkStopped

    document, pages, chunks = fixture_chunks(2)
    stop = Event()
    cache = {}

    def invoke(messages):
        stop.set()
        return {"entities": [], "relations": []}

    extractor = KnowledgeExtractor(
        Mock(invoke=invoke),
        stop_event=stop,
        on_validated=lambda chunk, result, usage: cache.update({chunk: result}),
    )
    with pytest.raises(GraphWorkStopped):
        extractor.extract(document, pages, chunks)
    assert cache == {}


def test_cached_replay_uses_no_database_checks_per_chunk():
    document, pages, chunks = fixture_chunks(100)
    check = Mock()
    extractor = KnowledgeExtractor(
        Mock(),
        checkpoints={chunk.id: {"entities": [], "relations": []} for chunk in chunks},
        check_current=check,
    )
    extractor.extract(document, pages, chunks)
    assert check.call_count <= 1


def test_invalid_paid_peer_does_not_discard_valid_peer_checkpoint():
    from pydantic import ValidationError

    document, pages, chunks = fixture_chunks(2)
    cache = {}
    model = Mock()
    model.invoke.side_effect = [
        {"entities": "invalid", "relations": []},
        {"entities": [], "relations": []},
    ]
    extractor = KnowledgeExtractor(
        model,
        max_concurrency=2,
        on_validated=lambda chunk, result, usage: cache.update({chunk: result}),
    )
    with pytest.raises(ValidationError):
        extractor.extract(document, pages, chunks)
    assert list(cache) == [chunks[1].id]


def test_cli_resumes_slices_and_processes_siblings(monkeypatch):
    from rdflib import Graph

    from app.knowledge_graph import indexing
    from app.knowledge_graph.checkpoints import GraphContinuation

    documents = [uuid4(), uuid4()]
    calls = []
    session = Mock()
    session.__enter__ = Mock(return_value=session)
    session.__exit__ = Mock(return_value=False)
    session.scalars.return_value.all.return_value = documents

    def index(_engine, _extractor, document):
        calls.append(document)
        if document == documents[0] and calls.count(document) < 3:
            raise GraphContinuation()
        return Graph()

    monkeypatch.setattr(indexing, "Session", Mock(return_value=session))
    monkeypatch.setattr(indexing, "get_engine", Mock())
    monkeypatch.setattr(indexing, "_make_extractor", Mock())
    monkeypatch.setattr(indexing, "index_document", index)
    monkeypatch.setattr("sys.argv", ["indexing"])
    assert indexing.main() == 0
    assert calls == [documents[0], documents[1], documents[0], documents[0]]
