from types import SimpleNamespace

from tokenizers import Tokenizer, models, pre_tokenizers

from app.models.document import DocumentPage
from app.services.chunking import ChunkingService


def test_embedding_factory_respects_window_without_mutating_shared_tokenizer():
    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.enable_truncation(max_length=6)
    embedding = SimpleNamespace(
        embedding_model=SimpleNamespace(model=SimpleNamespace(tokenizer=tokenizer))
    )
    service = ChunkingService.from_embedding(embedding)
    from uuid import uuid4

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
    assert all(len(counter.encode(chunk.text).ids) <= 6 for chunk in leaves)
    assert tokenizer.truncation["max_length"] == 6
