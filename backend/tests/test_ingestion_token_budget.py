# Il budget del tokenizer viene imposto durante la prova per rilevare troncamenti dei
# chunk o lotti di embedding oltre capacità.

import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
from pydantic import SecretStr
from tokenizers import Tokenizer, models, pre_tokenizers

from app.models.document import DocumentPage
from app.services.embedding import EmbeddingService
from app.services.ingestion import IngestionProcessor


def test_worker_embeds_complete_leaves_with_runtime_token_budget(monkeypatch):
    import app.services.embedding as dependencies

    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.enable_truncation(max_length=6)
    sent_batches = []

    def handle(request):
        body = json.loads(request.content)
        assert body["task"] == "retrieval.passage"
        assert body["dimensions"] == 768
        texts = body["input"]
        sent_batches.append(texts)
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": index, "embedding": [1.0] * 768}
                    for index in range(len(texts))
                ]
            },
        )

    monkeypatch.setattr(
        "app.services.ingestion.get_embedding_tokenizer", lambda: tokenizer
    )
    claim = SimpleNamespace(
        id=uuid4(), filename="budget.pdf", source=b"%PDF", collection_id=None
    )
    sentences = [f"Test passage {index}." for index in range(20)]
    text = " ".join(sentences)
    page = DocumentPage(document_id=claim.id, page_number=1, text=text)
    with (
        httpx.Client(transport=httpx.MockTransport(handle)) as client,
        patch(
            "app.services.pdf_extractor.PdfExtractorService.extract",
            return_value=[page],
        ),
    ):
        service = EmbeddingService(
            base_url="https://gateway.test/v1",
            api_key=SecretStr("test-gateway-key"),
            model="jina-ai/jina-embeddings-v5-text-small",
            client=client,
        )
        monkeypatch.setattr(dependencies, "get_embedding_service", lambda: service)
        _, _, chunks = IngestionProcessor().prepare(
            claim, lambda *_: None, lambda: None
        )
    # Si disabilita il troncamento per misurare la lunghezza integrale del testo
    # ricevuto dal gateway simulato.
    counter = Tokenizer.from_str(tokenizer.to_str())
    counter.no_truncation()
    assert sent_batches == [sentences]
    assert all(len(counter.encode(value).ids) <= 6 for value in sent_batches[0])
    assert all(
        chunk.embedding is not None for chunk in chunks if chunk.parent_id is not None
    )
