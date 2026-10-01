from ..repositories.vector import VectorRepository
from ..repositories.qdrant import QdrantVectorRepository
from qdrant_client import QdrantClient
from fastapi import Depends
from ..config import Settings


def get_vector_repository(settings: Settings = Depends(Settings)) -> VectorRepository:
    client = QdrantClient(url=settings.qdrant_url)
    collection_name = settings.qdrant_collection
    return QdrantVectorRepository(client, collection_name)
