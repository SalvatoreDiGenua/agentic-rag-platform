from ..repositories.vector import VectorRepository
from ..repositories.qdrant import QdrantVectorRepository
from qdrant_client import QdrantClient
from fastapi import Depends
from ..config import Settings
from ..dependencies.config import get_settings
from ..dependencies.embedding import get_embedding_service
from ..services.embedding import EmbeddingService


def get_vector_repository(
    settings: Settings = Depends(get_settings),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> VectorRepository:
    client = QdrantClient(url=settings.qdrant_url)
    collection_name = settings.qdrant_collection
    print(embedding_service.vector_size)
    return QdrantVectorRepository(
        client=client,
        collection_name=collection_name,
        vector_size=embedding_service.vector_size,
    )
