import json
from uuid import uuid4

import pytest

from app.models.document import DocumentRetrievedChunk, DocumentSourceSpan
from benchmarks.rag_quality import (
    GoldEvidence,
    load_gold,
    score_evidence,
    verified_chunk_anchors,
)

DIGEST = "1" * 64


def anchor(quote):
    return GoldEvidence(document_sha256=DIGEST, page_number=1, quote=quote)


def test_ranked_evidence_counts_each_gold_anchor_once():
    a, b, x = (anchor(text) for text in ("Prima prova", "Seconda prova", "Altro"))
    result = score_evidence(((a,), (b,)), ((a,), (a,), (x,)), k=3)
    assert result.recall == 0.5
    assert 0 < result.ndcg < 1
    assert not result.all_evidence_found


def test_one_ranked_chunk_can_cover_multiple_units_and_alternatives():
    a, alternative, b = (anchor(text) for text in ("Prima", "Alternativa", "Seconda"))
    result = score_evidence(((a, alternative), (b,)), ((alternative, b),), k=1)
    assert result.recall == result.ndcg == 1
    assert result.all_evidence_found


def test_gold_rejects_source_family_overlap(tmp_path):
    path = tmp_path / "gold.json"
    documents = [
        {"sha256": str(index) * 64, "family": "edizioni", "source": f"{index}.pdf"}
        for index in (1, 2)
    ]
    questions = [
        {
            "id": split,
            "query": "Quale testo?",
            "split": split,
            "language": "it",
            "category": "lookup",
            "document_families": ["edizioni"],
            "answerable": True,
            "reference_answer": "Testo",
            "required_phrases": ["Testo"],
            "evidence": [
                [{**anchor("Testo").model_dump(), "document_sha256": doc["sha256"]}]
            ],
        }
        for doc, split in zip(documents, ("dev", "test"), strict=True)
    ]
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "profile": "smoke",
                "documents": documents,
                "questions": questions,
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="family.*both splits"):
        load_gold(path)


def test_legacy_and_foreign_spans_do_not_count_as_exact_anchors():
    document_id, page_id, foreign_page_id = uuid4(), uuid4(), uuid4()
    chunk = DocumentRetrievedChunk(
        document_id=document_id,
        document_name="a.pdf",
        page_id=page_id,
        chunk_id=uuid4(),
        text="Testo",
        score=0.9,
    )
    page_catalog = {
        page_id: (document_id, 1, "Testo"),
        foreign_page_id: (uuid4(), 1, "Testo"),
    }
    assert verified_chunk_anchors(chunk, {document_id: DIGEST}, page_catalog) == ()
    chunk.source_spans = [
        DocumentSourceSpan(
            page_id=foreign_page_id,
            page_number=1,
            start_offset=0,
            end_offset=5,
            text="Testo",
        ),
        DocumentSourceSpan(
            page_id=page_id, page_number=1, start_offset=0, end_offset=5, text="Testo"
        ),
    ]
    assert verified_chunk_anchors(chunk, {document_id: DIGEST}, page_catalog) == (
        anchor("Testo"),
    )
