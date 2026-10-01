from ..services.embedding import EmbeddingService
from fastembed import TextEmbedding


def get_embedding_service() -> EmbeddingService:
    embedding_model = TextEmbedding(
        model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    )
    return EmbeddingService(embedding_model)
