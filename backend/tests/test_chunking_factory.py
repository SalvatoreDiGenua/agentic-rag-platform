# La prova distingue la costruzione del servizio di chunking dal caricamento del
# tokenizer richiesto dalla strategia.

from uuid import uuid4

from tokenizers import Tokenizer, models, pre_tokenizers

from app.dependencies.chunking import get_chunking_service
from app.models.document import DocumentPage


def test_chunking_dependency_loads_tokenizer_only_when_needed(monkeypatch):
    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.enable_truncation(max_length=6)
    tokenizer_requests = []

    def load_tokenizer():
        tokenizer_requests.append(True)
        return tokenizer

    monkeypatch.setattr(
        "app.services.embedding.get_embedding_tokenizer", load_tokenizer
    )
    service = get_chunking_service(object())
    assert tokenizer_requests == []

    pages = [
        DocumentPage(
            document_id=uuid4(),
            page_number=1,
            text="One two three. Four five six. Seven eight nine.",
        )
    ]
    chunks = service.chunk(pages, embed=False)
    counter = Tokenizer.from_str(tokenizer.to_str())
    counter.no_truncation()
    leaves = [
        chunk for chunk in chunks if chunk.id not in {c.parent_id for c in chunks}
    ]
    assert leaves
    assert len(tokenizer_requests) == 1
    assert all(len(counter.encode(chunk.text).ids) <= 6 for chunk in leaves)
    assert tokenizer.truncation["max_length"] == 6
