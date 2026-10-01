from ..services.embedding import EmbeddingService
from fastembed import TextEmbedding


def get_embedding_service() -> EmbeddingService:
    embedding_model = TextEmbedding(model_name="intfloat/multilingual-e5-large")
    return EmbeddingService(embedding_model)
