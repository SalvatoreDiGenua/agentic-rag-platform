from functools import lru_cache
from ..services.embedding import EmbeddingService
from fastembed import TextEmbedding
from ..config import Settings
from fastapi import Depends
from .config import get_settings


@lru_cache
def get_embedding_service(
    settings: Settings = Depends(get_settings),
) -> EmbeddingService:
    model_name = settings.embedding_model
    embedding_model = TextEmbedding(model_name=model_name)
    return EmbeddingService(embedding_model)
