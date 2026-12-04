# La deduplicazione deve conservare il primo rappresentante di ogni gruppo e lasciare in
# ordine i chunk distinti.

from app.services.chunk_utils import deduplicate_chunks
from tests.helpers import make_chunk


def test_removes_near_identical_chunks_keeping_the_first():
    first = make_chunk("Il contratto prevede un preavviso di 30 giorni.", score=0.9)
    dup = make_chunk("Il contratto prevede un preavviso di 30 giorni!", score=0.8)
    other = make_chunk("La sede legale si trova a Milano.", score=0.7)

    result = deduplicate_chunks([first, dup, other])

    assert result == [first, other]


def test_keeps_distinct_chunks_and_order():
    chunks = [
        make_chunk(f"argomento diverso numero {i} con parole uniche{i}")
        for i in range(4)
    ]
    assert deduplicate_chunks(chunks) == chunks


def test_empty_input():
    assert deduplicate_chunks([]) == []
