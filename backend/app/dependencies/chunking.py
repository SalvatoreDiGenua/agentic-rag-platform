from collections.abc import Callable
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from tokenizers import Tokenizer

from ..services.chunking import DEFAULT_CHILD_TOKENS, ChunkingService
from ..services.document_structure import normalize_text
from ..services.embedding import EmbeddingService
from .embedding import get_embedding_service


@lru_cache(maxsize=2)
def _token_budget(tokenizer: Tokenizer) -> tuple[Callable[[str], list[int]], int]:
    child_limit = DEFAULT_CHILD_TOKENS
    if truncation := tokenizer.truncation:
        child_limit = min(
            child_limit,
            truncation["max_length"] - tokenizer.num_special_tokens_to_add(False),
        )
    # Measure full text, including parents longer than the embedding window,
    # without changing the tokenizer shared by embedding requests.
    counter = Tokenizer.from_str(tokenizer.to_str())
    counter.no_truncation()
    counter.no_padding()

    def encode(text: str) -> list[int]:
        return counter.encode(normalize_text(text), add_special_tokens=False).ids

    return encode, child_limit


def get_chunking_service(
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
) -> ChunkingService:
    model = getattr(embedding_service, "embedding_model", None)
    tokenizer = getattr(getattr(model, "model", None), "tokenizer", None)
    if tokenizer is None:
        return ChunkingService(embedding_service)
    encode, child_limit = _token_budget(tokenizer)
    return ChunkingService(
        embedding_service, tokenizer=encode, child_token_limit=child_limit
    )
