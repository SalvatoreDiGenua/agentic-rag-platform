"""Verify the frozen AI Act corpus and runner-compatible annotations offline."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from pypdf import PdfReader

from app.services.pdf_extractor import _extract_page_text
from benchmarks.graph_rag import Dataset, Reference, _matches

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[3] / "backend"
CORPUS = BACKEND / "data" / "ai_act"
SYNTHETIC_NAMES = ("Valdombra", "Lince-47", "Quarzo-Lab", "Nebbia-19", "Larice-42", "Onice-Delta")


def verify() -> dict:
    manifest = json.loads((CORPUS / "manifest.json").read_bytes())
    readers = {}
    hashes = {}
    for metadata in manifest["documents"]:
        file = CORPUS / metadata["filename"]
        pdf = file.read_bytes()
        hashes[file.name] = hashlib.sha256(pdf).hexdigest()
        assert hashes[file.name] == metadata["sha256"], file
        assert len(pdf) == metadata["bytes"], file
        reader = PdfReader(file)
        assert len(reader.pages) == metadata["pages"], file
        readers[file.name] = reader
    assert set(readers) == {file.name for file in CORPUS.glob("*.pdf")}
    assert len(set(hashes.values())) == len(readers) == manifest["pdf_count"]
    assert sum(len(pdf.pages) for pdf in readers.values()) == manifest["total_pages"]
    assert sum(row["bytes"] for row in manifest["documents"]) == manifest["total_bytes"]

    ids, queries, referenced = set(), set(), set()
    families, page_text, partitions = {}, {}, {}
    for split, per_category in (("dev", 1), ("calibration", 1), ("test", 4)):
        file = HERE / f"ai-act-{split}.json"
        blob = file.read_bytes()
        dataset = Dataset.model_validate_json(blob)
        assert dataset.corpus == "real" and not dataset.documents, file
        counts = Counter(q.category for q in dataset.questions)
        assert len(counts) == 6 and set(counts.values()) == {per_category}, file
        anchors = 0
        for raw, question in zip(json.loads(blob)["questions"], dataset.questions, strict=True):
            query = " ".join(question.query.casefold().split())
            assert question.id not in ids and query not in queries, question.id
            ids.add(question.id)
            queries.add(query)
            assert families.setdefault(raw["topic_family"], split) == split, question.id
            assert bool(question.evidence) == (question.category != "insufficient_evidence")
            assert bool(question.graph_path) == (question.category == "multi_hop")
            assert not question.graph_path or (
                len(question.graph_path) >= 5 and len(question.graph_path) % 2 == 1
            ), question.id
            docs = {ref.document for ref in question.evidence}
            if question.category == "multi_document":
                assert len(docs) >= 2, question.id
            referenced.update(docs)
            for ref in question.evidence:
                key = ref.document, ref.page
                assert ref.quote and ref.page <= len(readers[ref.document].pages), (question.id, ref)
                if key not in page_text:
                    page_text[key] = _extract_page_text(readers[ref.document].pages[ref.page - 1])
                actual = Reference(document=ref.document, page=ref.page, quote=page_text[key])
                assert _matches(actual, ref), (question.id, ref)
                anchors += 1
        partitions[split] = {
            "questions": len(dataset.questions),
            "categories": dict(counts),
            "anchors": anchors,
            "sha256": hashlib.sha256(blob).hexdigest(),
        }
    assert referenced == set(readers)

    for reader in readers.values():
        for page in reader.pages:
            text = (page.extract_text() or "").casefold()
            assert all(name.casefold() not in text for name in SYNTHETIC_NAMES)
    synthetic = Dataset.model_validate_json((BACKEND / "benchmarks" / "synthetic.json").read_bytes())
    return {
        "corpus": {
            "pdfs": len(readers),
            "pages": manifest["total_pages"],
            "bytes": manifest["total_bytes"],
            "sha256": hashes,
        },
        "partitions": partitions,
        "anchor_extractor": "app.services.pdf_extractor._extract_page_text",
        "anchor_matching": "benchmarks.graph_rag._matches",
        "synthetic_control_questions": len(synthetic.questions),
        "fictional_names_absent_from_extracted_corpus": len(SYNTHETIC_NAMES),
    }


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
