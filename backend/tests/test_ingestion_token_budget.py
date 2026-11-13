from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from tokenizers import Tokenizer, models, pre_tokenizers

from app.models.document import DocumentPage
from app.services.ingestion import IngestionProcessor


def test_worker_embeds_complete_leaves_with_runtime_token_budget(monkeypatch):
    import app.dependencies.embedding as dependencies

    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.enable_truncation(max_length=6)
    sent = []

    class Embedding:
        vector_size = 1

        def embed_many(self, texts):
            sent.extend(texts)
            return [[1.0] for _ in texts]

    monkeypatch.setattr(
        dependencies, "get_embedding_tokenizer", lambda: tokenizer, raising=False
    )
    monkeypatch.setattr(dependencies, "get_embedding_service", Embedding)
    claim = SimpleNamespace(
        id=uuid4(), filename="budget.pdf", source=b"%PDF", collection_id=None
    )
    text = "One two three. Four five six. Seven eight nine. Ten eleven twelve."
    page = DocumentPage(document_id=claim.id, page_number=1, text=text)
    with patch(
        "app.services.pdf_extractor.PdfExtractorService.extract", return_value=[page]
    ):
        _, _, chunks = IngestionProcessor().prepare(
            claim, lambda *_: None, lambda: None
        )
    counter = Tokenizer.from_str(tokenizer.to_str())
    counter.no_truncation()
    assert sent and all(len(counter.encode(value).ids) <= 6 for value in sent)
    assert " ".join(sent) == text
    assert all(
        chunk.embedding is not None for chunk in chunks if chunk.parent_id is not None
    )
