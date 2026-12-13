# Il replay deve riusare i risultati già convalidati senza interrogare di nuovo il
# modello per i chunk coperti dal checkpoint.

from threading import Event
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest

from app.knowledge_graph.extraction import KnowledgeExtractor
from app.models.document import DocumentChunk, DocumentPage, DocumentSourceSpan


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
        patch(
            "app.knowledge_graph.extraction.monotonic",
            side_effect=lambda: 11 if cache else 0,
        ),
        pytest.raises(GraphContinuation),
    ):
        extractor.extract(document, pages, chunks)
    assert list(cache) == [chunks[0].id]
    extractor.extract(document, pages, chunks)
    assert len(calls) == 3


@pytest.mark.parametrize("reuse", [False, True])
def test_checkpoint_is_schema_revalidated_and_never_sent_to_provider(reuse):
    from pydantic import ValidationError

    document, pages, chunks = fixture_chunks(1)
    model = Mock()
    extractor = KnowledgeExtractor(
        model,
        checkpoints={
            chunks[0].id: {"entities": [], "relations": [{"predicate": "invented"}]}
        },
        reuse_identical_inputs=reuse,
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
    model.invoke.side_effect = lambda messages: {
        "entities": "invalid" if "Concept 0." in messages[-1][1] else [],
        "relations": [],
    }
    extractor = KnowledgeExtractor(
        model,
        max_concurrency=2,
        on_validated=lambda chunk, result, usage: cache.update({chunk: result}),
    )
    with pytest.raises(ValidationError):
        extractor.extract(document, pages, chunks)
    assert list(cache) == [chunks[1].id]


def identical_chunks(count):
    document, pages, chunks = fixture_chunks(count)
    for page, chunk in zip(pages, chunks, strict=True):
        page.text = chunk.text = "A repeated definition."
    return document, pages, chunks


def test_reuse_interruption_checkpoints_each_chunk_and_resumes_pending_group():
    from app.knowledge_graph.checkpoints import GraphWorkStopped

    document, pages, chunks = identical_chunks(3)
    cache = {}
    stop = Event()
    model = Mock()
    model.invoke.return_value = {"entities": [], "relations": []}

    def save(chunk, result, usage):
        cache[chunk] = result
        stop.set()

    first = KnowledgeExtractor(
        model, reuse_identical_inputs=True, on_validated=save, stop_event=stop
    )
    with pytest.raises(GraphWorkStopped):
        first.extract(document, pages, chunks)
    assert list(cache) == [chunks[0].id]
    assert first.counts.model_calls == 1

    second = KnowledgeExtractor(
        model,
        reuse_identical_inputs=True,
        checkpoints=cache,
        on_validated=lambda chunk, result, usage: cache.update({chunk: result}),
    )
    second.extract(document, pages, chunks)
    assert list(cache) == [chunk.id for chunk in chunks]
    assert second.counts.model_calls == 1
    assert model.invoke.call_count == 2


def test_reuse_keeps_historical_payloads_separate_from_the_pending_group():
    from rdflib import RDFS, Literal

    from app.knowledge_graph.rdf import KG

    document, pages, chunks = identical_chunks(4)

    def extraction(label):
        return {
            "entities": [
                {
                    "id": "concept",
                    "name": label,
                    "kind": "Concept",
                    "quote": pages[0].text,
                }
            ],
            "relations": [],
        }

    model = Mock()
    model.invoke.return_value = extraction("definition")
    extractor = KnowledgeExtractor(
        model,
        reuse_identical_inputs=True,
        checkpoints={
            chunks[0].id: extraction("repeated"),
            chunks[1].id: extraction("repeated definition"),
        },
    )
    graph = extractor.extract(document, pages, chunks)

    assert extractor.counts.model_calls == 1
    expected = {
        "repeated": [chunks[0]],
        "repeated definition": [chunks[1]],
        "definition": chunks[2:],
    }
    for label, sources in expected.items():
        (entity,) = graph.subjects(RDFS.label, Literal(label))
        assert {
            graph.value(evidence, KG.sourceChunk)
            for evidence in graph.objects(entity, KG.hasEvidence)
        } == {KG[f"chunk/{chunk.id}"] for chunk in sources}


def test_invalid_reuse_group_does_not_discard_successful_group():
    from pydantic import ValidationError

    document, pages, chunks = identical_chunks(4)
    for index in (1, 3):
        pages[index].text = chunks[index].text = "A different definition."
    model = Mock()
    model.invoke.side_effect = lambda messages: (
        {"entities": [], "relations": []}
        if "different" in messages[-1][1]
        else {"entities": "invalid", "relations": []}
    )
    cache = {}
    extractor = KnowledgeExtractor(
        model,
        max_concurrency=2,
        reuse_identical_inputs=True,
        on_validated=lambda chunk, result, usage: cache.update({chunk: result}),
    )

    with pytest.raises(ValidationError):
        extractor.extract(document, pages, chunks)

    assert list(cache) == [chunks[1].id, chunks[3].id]
    assert extractor.counts.model_calls == 2


def test_reuse_keeps_inputs_with_same_spans_in_different_order_separate():
    document, pages, chunks = identical_chunks(2)
    spans = []
    texts = ["first", "second"]
    for page, text in zip(pages, texts, strict=True):
        page.text = text
        spans.append(
            DocumentSourceSpan(
                page_id=page.id,
                page_number=page.page_number,
                start_offset=0,
                end_offset=len(text),
                text=text,
            )
        )
    for chunk, ordered in zip(chunks, [spans, spans[::-1]], strict=True):
        chunk.source_spans = ordered
        chunk.text = " ".join(span.text for span in ordered)
    model = Mock()
    model.invoke.return_value = {"entities": [], "relations": []}
    extractor = KnowledgeExtractor(model, reuse_identical_inputs=True)

    extractor.extract(document, pages, chunks)

    assert [call.args[0][-1][1] for call in model.invoke.call_args_list] == [
        '["first", "second"]',
        '["second", "first"]',
    ]


def test_index_benchmark_totals_model_usage_once_per_slice(monkeypatch):
    from rdflib import RDF, Graph, Literal

    from app.knowledge_graph.checkpoints import GraphContinuation
    from app.knowledge_graph.extraction import ExtractionCounts
    from app.knowledge_graph.rdf import KG
    from benchmarks import graph_build

    document, collection, page = uuid4(), uuid4(), uuid4()
    statement, source = KG["relation/one"], KG["evidence/one"]
    graph = Graph()
    for triple in [
        (statement, RDF.type, KG.Relation),
        (statement, KG.hasEvidence, source),
        (source, KG.sourcePage, KG[f"page/{page}"]),
        (source, KG.startOffset, Literal(3)),
        (source, KG.endOffset, Literal(9)),
    ]:
        graph.add(triple)
    calls = iter([(2, (10, 5)), (1, (4, 3)), (0, None)])

    def index(_engine, extractor, document_id, *, expected_collection_id):
        assert extractor.reuse_identical_inputs
        assert document_id == document
        assert expected_collection_id == collection
        count, usage = next(calls)
        extractor.counts = ExtractionCounts(model_calls=count, missing_quote=2)
        extractor.token_usage = usage
        if count:
            raise GraphContinuation()
        return graph

    monkeypatch.setattr(graph_build, "index_document", index)
    result = graph_build.benchmark_document_index(
        Mock(),
        KnowledgeExtractor(Mock(), reuse_identical_inputs=True),
        document,
        collection_id=collection,
        reference={(str(statement), str(KG[f"page/{page}"]), 3, 9)},
    )

    assert result["model_calls"] == 3
    assert result["input_tokens"] == 14
    assert result["output_tokens"] == 8
    assert result["slices"] == 3
    assert result["assertions"] == 1
    assert result["occurrences"] == 1
    assert result["missing_quote"] == 2
    assert result["span_recall"] == 1.0


@pytest.mark.parametrize("override", [None, "", "  provider/graph-model  "])
def test_extractor_uses_independent_model_setting(monkeypatch, override):
    from app.config import Settings
    from app.knowledge_graph import indexing

    monkeypatch.delenv("GRAPH_INDEX_MODEL", raising=False)
    if override is not None:
        monkeypatch.setenv("GRAPH_INDEX_MODEL", override)
    settings = Settings(
        _env_file=None,
        OMNIROUTE_URL="http://local/v1/chat/completions",
        OMNIROUTE_API_KEY="unit-test",
        OMNIROUTE_MODEL="chat-model",
        ONTOLOGY_MODEL="ontology-model",
        OPEN_AI_URL="http://local/v1",
        POSTGRES_HOST="localhost",
        POSTGRES_PORT=5432,
        POSTGRES_DB="unit-test",
        POSTGRES_USER="unit-test",
        POSTGRES_PASSWORD="unit-test",
    )
    monkeypatch.setattr(indexing, "get_settings", lambda: settings)

    extractor = indexing._make_extractor()

    assert extractor.model.model_name == (
        "provider/graph-model" if override else "chat-model"
    )
    assert extractor.model.reasoning_effort == "low"
    assert settings.omniroute_model == "chat-model"
    assert settings.ontology_model == "ontology-model"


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


def test_refill_before_slow_peer():
    from threading import Lock

    _, pages, chunks = fixture_chunks(6)
    saved = []
    release = Event()
    lock = Lock()
    active = peak = 0

    def invoke(messages):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            if "Concept 0." in messages[-1][1]:
                assert release.wait(2), "free slots were not refilled"
            return {"entities": [], "relations": []}
        finally:
            with lock:
                active -= 1

    def save(chunk, result, usage):
        saved.append(chunk)
        if len(saved) == 3:
            release.set()

    extractor = KnowledgeExtractor(
        Mock(invoke=invoke), max_concurrency=2, on_validated=save
    )
    rows = list(extractor._responses(chunks, {p.id: p for p in pages}))
    assert [row[0] for row in rows] == [chunk.id for chunk in chunks]
    assert saved[:3] == [chunk.id for chunk in chunks[1:4]]
    assert peak == 2


def test_vocabulary_rendered_once_per_configured_extractor():
    document, pages, chunks = fixture_chunks()
    model = Mock()
    model.invoke.return_value = {"entities": [], "relations": []}
    base = KnowledgeExtractor(model)
    for marker in ("one", "two"):
        vocab = Mock(
            collection_id=uuid4(),
            class_ids=("Entity", "Concept"),
            predicate_ids=("uses",),
        )
        vocab.prompt.return_value = marker
        base.for_collection(vocab.collection_id, vocab).extract(document, pages, chunks)
        vocab.prompt.assert_called_once()
        assert all(
            call.args[0][0][1].endswith(marker) for call in model.invoke.call_args_list
        )
        model.reset_mock()


def test_failure_during_checkpoint_prevents_refill():
    from concurrent.futures import Future

    document, pages, chunks = fixture_chunks()
    first, second, third = Future(), Future(), Future()
    first.set_result({"entities": [], "relations": []})
    third.set_result({"entities": [], "relations": []})
    saved = []

    def save(chunk, result, usage):
        saved.append(chunk)
        if chunk == chunks[0].id:
            second.set_exception(TimeoutError("provider"))

    extractor = KnowledgeExtractor(Mock(), max_concurrency=2, on_validated=save)
    with patch("app.knowledge_graph.extraction.ThreadPoolExecutor") as pool:
        submit = pool.return_value.__enter__.return_value.submit
        submit.side_effect = [first, second, third]
        with pytest.raises(TimeoutError, match="provider"):
            extractor.extract(document, pages, chunks)
    assert saved == [chunks[0].id]
    assert extractor.counts.model_calls == 2


@pytest.mark.parametrize("fails", [True, False], ids=["timeout", "success"])
def test_peer_finishing_during_refill_check_is_processed_before_submit(fails):
    from concurrent.futures import Future

    document, pages, chunks = fixture_chunks(4)
    first, second, third, fourth = (Future() for _ in chunks)
    valid = {"entities": [], "relations": []}
    first.set_result(valid)
    third.set_result(valid)
    fourth.set_result(valid)
    saved = []

    def check_current():
        # The first check after saving chunk 0 guards the next dispatch.
        if saved and not second.done():
            if fails:
                second.set_exception(TimeoutError("provider"))
            else:
                second.set_result(valid)

    def save(chunk, result, usage):
        if chunk == chunks[1].id:
            assert submit.call_count == 2
        if chunk == chunks[2].id and not fails:
            # Both slots should be refilled once the peer has been saved.
            assert submit.call_count == 4
        saved.append(chunk)

    extractor = KnowledgeExtractor(
        Mock(), max_concurrency=2, check_current=check_current, on_validated=save
    )
    with patch("app.knowledge_graph.extraction.ThreadPoolExecutor") as pool:
        submit = pool.return_value.__enter__.return_value.submit
        submit.side_effect = [first, second, third, fourth]
        if fails:
            with pytest.raises(TimeoutError, match="provider"):
                extractor.extract(document, pages, chunks)
            assert submit.call_count == 2
            assert saved == [chunks[0].id]
        else:
            extractor.extract(document, pages, chunks)
            assert submit.call_count == 4
            assert saved == [chunk.id for chunk in chunks]


def test_deadline_drains_active_peer_before_continuation():
    from app.knowledge_graph.checkpoints import GraphContinuation

    document, pages, chunks = fixture_chunks()
    saved = []
    release = Event()

    def invoke(messages):
        if "Concept 1." in messages[-1][1]:
            assert release.wait(2)
        return {"entities": [], "relations": []}

    def save(chunk, result, usage):
        saved.append(chunk)
        release.set()

    extractor = KnowledgeExtractor(
        Mock(invoke=invoke), max_concurrency=2, on_validated=save, slice_seconds=10
    )
    with (
        patch(
            "app.knowledge_graph.extraction.monotonic",
            side_effect=lambda: 11 if saved else 0,
        ),
        pytest.raises(GraphContinuation),
    ):
        extractor.extract(document, pages, chunks)
    assert saved == [chunks[0].id, chunks[1].id]
    assert extractor.counts.model_calls == 2


def test_cached_chunks_precede_noncontiguous_reuse_groups():
    _, pages, chunks = fixture_chunks(4)
    pages[3].text = chunks[3].text = pages[0].text
    model = Mock()
    model.invoke.return_value = {"entities": [], "relations": []}
    extractor = KnowledgeExtractor(
        model,
        max_concurrency=2,
        reuse_identical_inputs=True,
        checkpoints={chunks[1].id: {"entities": [], "relations": []}},
    )
    rows = extractor._responses(chunks, {p.id: p for p in pages})
    assert [row[0] for row in rows] == [chunks[i].id for i in (1, 0, 3, 2)]
    assert extractor.counts.model_calls == 2
