# Gli esempi comprendono confini di pagina e testo ripetuto per verificare che ogni
# chunk conservi gli offset e il collegamento al proprio contesto.

from uuid import uuid4

import pytest
from tokenizers import Regex, Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Sequence, Split

from app.models.document import DocumentPage
from app.services.chunking import ChunkingService
from app.services.pdf_layout import PageBlock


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


def _table():
    rows = ("Rotor assembly large\t7\t42", "Brake assembly small\t3\t18")
    page = DocumentPage(document_id=uuid4(), page_number=1, text="\n".join(rows))
    blocks = [
        PageBlock(
            kind="table_row",
            page_number=1,
            start_offset=page.text.index(row),
            end_offset=page.text.index(row) + len(row),
            heading_path=("Hardware catalog", "Spares"),
            table_id="table-1",
            row_index=index,
            table_headers=("Item", "Quantity", "Price"),
        )
        for index, row in enumerate(rows)
    ]
    return page, blocks, rows


def test_table_headers_contextualize_embedding_without_creating_a_citation():
    page, blocks, rows = _table()
    embedder = FakeEmbedder()
    service = ChunkingService(embedder, tokenizer=str.split, child_token_limit=9)
    chunks = service.chunk([page], blocks=blocks, embed=False)
    service.embed_chunks(chunks)
    leaves = [chunk for chunk in chunks if chunk.embedding is not None]
    assert len(leaves) == 2
    assert all(
        chunk.embedding_text is None for chunk in chunks if chunk.embedding is None
    )
    for leaf, row in zip(leaves, rows, strict=True):
        assert leaf.text == " ".join(row.split())
        assert leaf.embedding_text == f"Spares\nItem\tQuantity\tPrice\n{leaf.text}"
        (span,) = leaf.source_spans
        assert span.text == page.text[span.start_offset : span.end_offset] == row
    assert embedder.embedded == [leaf.embedding_text for leaf in leaves]


def test_context_prefix_fits_embedding_token_budget():
    page, blocks, _ = _table()
    embedder = FakeEmbedder()
    chunks = ChunkingService(embedder, tokenizer=str.split, child_token_limit=10).chunk(
        [page], blocks=blocks
    )
    assert len(chunks) == 1
    assert chunks[0].embedding_text is None
    assert embedder.embedded == [chunks[0].text]
    assert len(embedder.embedded[0].split()) == 10


@pytest.mark.parametrize(
    ("token_limit", "expected"), [(5, "Rotor 7"), (8, "Spares\nItem\tQty\nRotor 7")]
)
def test_context_budget_counts_tabs_and_newlines_in_embedding_payload(
    token_limit, expected
):
    tokenizer = Tokenizer(WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = Sequence(
        [Split(" ", "removed"), Split(Regex(r"[\t\n]"), "isolated")]
    )
    tokenizer.enable_truncation(max_length=token_limit)
    page = DocumentPage(document_id=uuid4(), page_number=1, text="Rotor\t7")
    block = PageBlock(
        kind="table_row",
        page_number=1,
        start_offset=0,
        end_offset=len(page.text),
        heading_path=("Spares",),
        table_id="table-1",
        row_index=0,
        table_headers=("Item", "Qty"),
    )
    embedder = FakeEmbedder()
    ChunkingService.from_tokenizer(tokenizer, embedder).chunk([page], blocks=[block])

    counter = Tokenizer.from_str(tokenizer.to_str())
    counter.no_truncation()
    assert tokenizer.truncation["max_length"] == token_limit
    assert len(counter.encode("Spares\nItem\tQty\nRotor 7").ids) == 8
    assert embedder.embedded == [expected]
    assert len(counter.encode(embedder.embedded[0]).ids) <= token_limit


def test_legacy_embedding_uses_original_text():
    page, _, _ = _table()
    embedder = FakeEmbedder()
    chunks = ChunkingService(embedder, tokenizer=str.split, child_token_limit=12).chunk(
        [page]
    )
    assert [chunk.embedding_text for chunk in chunks] == [None]
    assert embedder.embedded == [chunks[0].text]


def test_usable_blocks_must_cover_the_canonical_page_before_chunking():
    page, blocks, _ = _table()
    service = ChunkingService(FakeEmbedder(), tokenizer=str.split, child_token_limit=12)

    chunks = service.chunk([page], blocks=blocks[1:], embed=False)

    assert len(chunks) == 1
    assert chunks[0].source_spans[0].text == page.text
    assert chunks[0].embedding_text is None


def test_late_span_lookup():
    from app.models.document import DocumentSourceSpan
    from app.services.document_structure import SourceText

    class Spans(list):
        reads = 0

        def __getitem__(self, index):
            self.reads += 1
            return super().__getitem__(index)

        def __iter__(self):
            for i in range(len(self)):
                yield self[i]

    spans = Spans()
    for i in range(1024):
        spans.append(
            (
                i * 5,
                DocumentSourceSpan(
                    page_id=uuid4(),
                    page_number=i + 1,
                    start_offset=10,
                    end_offset=14,
                    text="echo",
                ),
            )
        )
    source = SourceText(" ".join(["echo"] * 1024), spans)
    result = source.page_spans(1022 * 5 + 1, 1023 * 5 + 2)
    assert [(s.page_number, s.start_offset, s.end_offset, s.text) for s in result] == [
        (1023, 11, 14, "cho"),
        (1024, 10, 12, "ec"),
    ]
    assert spans.reads <= 15
    assert source.page_spans(4, 5) == []
