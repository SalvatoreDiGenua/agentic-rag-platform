from functools import lru_cache

from tokenizers import Tokenizer

from ..services.embedding import EmbeddingService, load_embedding_tokenizer
from .config import get_settings


def get_embedding_tokenizer() -> Tokenizer:
    return load_embedding_tokenizer(get_settings().chunking_tokenizer_path)


@lru_cache
def get_embedding_service() -> EmbeddingService:
    settings = get_settings()
    return EmbeddingService(
        base_url=settings.open_ai_url,
        api_key=settings.omniroute_api_key,
        model=settings.embedding_model,
    )
