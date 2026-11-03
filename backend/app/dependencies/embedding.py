from functools import lru_cache
from ..services.embedding import EmbeddingService
from fastembed import TextEmbedding
from ..config import Settings
from ..constants import VECTOR_DIMENSIONS
from .config import get_settings


@lru_cache
def get_embedding_service() -> EmbeddingService:
    settings: Settings = get_settings()
    model_name = settings.embedding_model
    embedding_model = TextEmbedding(model_name=model_name)
    service = EmbeddingService(embedding_model)
    if service.vector_size != VECTOR_DIMENSIONS:
        raise ValueError(
            f"Embedding model dimension {service.vector_size} does not match "
            f"the database vector dimension {VECTOR_DIMENSIONS}. "
            "Migrate and re-embed the corpus before switching models."
        )
    return service
