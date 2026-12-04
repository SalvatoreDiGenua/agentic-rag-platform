# Gli esempi comprendono confini di pagina e testo ripetuto per verificare che ogni
# chunk conservi gli offset e il collegamento al proprio contesto.

from uuid import uuid4

from app.models.document import DocumentPage
from app.services.chunking import ChunkingService


class FakeEmbedder:
    def __init__(self):
        self.embedded = []

    def embed_many(self, texts):
        self.embedded.extend(texts)
        return [[0.0] for _ in texts]


def test_cross_page_paragraph_retains_exact_spans_and_parent():
    document_id = uuid4()
    pages = [
        DocumentPage(
            document_id=document_id,
            page_number=4,
            text=(
                "3.2    Multi-Head Attention\n\n"
                "The model projects the inputs, yielding per-head\n\n"
                "    4To illustrate the previous result.\n\n       4"
            ),
        ),
        DocumentPage(
            document_id=document_id,
            page_number=5,
            text=(
                "output values. These are concatenated and projected.\n\n"
                "Each head attends to a different representation subspace.\n\n"
                "3.3    Feedforward Layers\n\n"
                "Each position has a feedforward layer.\n\n       5"
            ),
        ),
    ]
    embedder = FakeEmbedder()
    chunks = ChunkingService(embedder, tokenizer=str.split, child_token_limit=21).chunk(
        pages
    )

    leaves = [chunk for chunk in chunks if chunk.embedding is not None]
    seam = next(
        chunk for chunk in leaves if "yielding per-head output values." in chunk.text
    )
    parent = next(chunk for chunk in chunks if chunk.id == seam.parent_id)
    assert parent.embedding is None
    assert parent.parent_id is None
    assert seam.text in parent.text
    assert "4To illustrate" not in seam.text
    assert any("4To illustrate" in chunk.text for chunk in leaves)
    assert list(dict.fromkeys(span.page_number for span in seam.source_spans)) == [4, 5]
    assert seam.page_id == pages[0].id
    stored_text = {page.id: page.text for page in pages}
    for chunk in chunks:
        for span in chunk.source_spans:
            assert (
                stored_text[span.page_id][span.start_offset : span.end_offset]
                == span.text
            )
    assert embedder.embedded == [chunk.text for chunk in leaves]
    assert len({(chunk.page_id, chunk.chunk_index) for chunk in chunks}) == len(chunks)


def test_paragraphs_split_at_sentences_under_leaf_budget():
    page = DocumentPage(
        document_id=uuid4(),
        page_number=1,
        text="One short sentence. Another short sentence. Final short sentence.",
    )
    chunks = ChunkingService(
        FakeEmbedder(),
        tokenizer=str.split,
        child_token_limit=4,
    ).chunk([page])
    leaves = [chunk for chunk in chunks if chunk.embedding is not None]
    assert [chunk.text for chunk in leaves] == [
        "One short sentence.",
        "Another short sentence.",
        "Final short sentence.",
    ]
    assert len({chunk.parent_id for chunk in leaves}) == 1
    assert leaves[0].parent_id is not None


def test_repeated_leaf_text_keeps_its_own_offsets():
    page = DocumentPage(
        document_id=uuid4(),
        page_number=1,
        text="Opening words. Same sentence. Same sentence.",
    )
    chunks = ChunkingService(
        FakeEmbedder(), tokenizer=str.split, child_token_limit=4
    ).chunk([page])

    repeated = next(chunk for chunk in chunks if chunk.text == "Same sentence.")
    assert repeated.source_spans[0].start_offset == page.text.rindex(repeated.text)


def test_soft_hyphen_artifact_produces_no_chunk():
    page = DocumentPage(document_id=uuid4(), page_number=1, text="\u00ad")
    embedder = FakeEmbedder()

    assert ChunkingService(embedder).chunk([page]) == []
    assert embedder.embedded == []


def test_document_sections_and_missing_pages_break_continuations():
    document_id = uuid4()
    pages = [
        DocumentPage(
            document_id=document_id, page_number=1, text="First paragraph stops"
        ),
        DocumentPage(
            document_id=document_id,
            page_number=2,
            text="2.    New Section\n\nAnother paragraph stops",
        ),
        DocumentPage(
            document_id=document_id, page_number=4, text="at the next known page."
        ),
    ]
    chunks = ChunkingService(FakeEmbedder()).chunk(pages)

    assert len(chunks) == 3
    assert all(
        len({span.page_id for span in chunk.source_spans}) == 1 for chunk in chunks
    )
    assert all(chunk.parent_id is None for chunk in chunks)


def test_parse_and_embedding_stages_are_separate_with_batch_progress():
    page = DocumentPage(
        document_id=uuid4(),
        page_number=1,
        text="One short sentence. Another short sentence. Final short sentence.",
    )
    embedder = FakeEmbedder()
    service = ChunkingService(embedder, tokenizer=str.split, child_token_limit=4)
    progress = []
    chunks = service.chunk([page], embed=False, progress=lambda *p: progress.append(p))
    assert embedder.embedded == []
    assert progress[-1][0] == progress[-1][1]
    embedding_progress = []
    service.embed_chunks(
        chunks, batch_size=2, progress=lambda *p: embedding_progress.append(p)
    )
    assert embedding_progress == [(0, 3), (2, 3), (3, 3)]
    assert len([c for c in chunks if c.embedding is not None]) == 3


def test_chunk_capacity_rejects_before_embedding():
    import pytest

    from app.errors import DocumentCapacityError

    page = DocumentPage(
        document_id=uuid4(),
        page_number=1,
        text="One short sentence. Another short sentence. Final short sentence.",
    )
    embedder = FakeEmbedder()
    with pytest.raises(DocumentCapacityError):
        ChunkingService(embedder, tokenizer=str.split, child_token_limit=4).chunk(
            [page], max_chunks=1
        )
    assert embedder.embedded == []


def test_embedding_rejects_bad_cardinality_dimensions_and_nonfinite_vectors():
    from unittest.mock import Mock

    import pytest

    page = DocumentPage(
        document_id=uuid4(), page_number=1, text="A searchable sentence."
    )
    embedder = Mock(vector_size=2)
    service = ChunkingService(embedder)
    for output in ([], [[1.0]], [[1.0, float("nan")]]):
        chunks = service.chunk([page], embed=False)
        embedder.embed_many.return_value = output
        with pytest.raises(ValueError):
            service.embed_chunks(chunks)


def test_embedding_callback_cancellation_prevents_next_batch():
    import pytest

    page = DocumentPage(
        document_id=uuid4(),
        page_number=1,
        text="One short sentence. Another short sentence. Final short sentence.",
    )
    embedder = FakeEmbedder()
    service = ChunkingService(embedder, tokenizer=str.split, child_token_limit=4)
    chunks = service.chunk([page], embed=False)

    def cancel(done, total):
        if done == 1:
            raise InterruptedError()

    with pytest.raises(InterruptedError):
        service.embed_chunks(chunks, batch_size=1, progress=cancel)
    assert len(embedder.embedded) == 1
