from ..repositories.vector import VectorRepository
from ..repositories.qdrant import QdrantVectorRepository
from qdrant_client import QdrantClient
from fastapi import Depends
from ..config import Settings
from ..dependencies.config import get_settings


def get_vector_repository(
    settings: Settings = Depends(get_settings),
) -> VectorRepository:
    client = QdrantClient(url=settings.qdrant_url)
    collection_name = settings.qdrant_collection
    return QdrantVectorRepository(client, collection_name)
