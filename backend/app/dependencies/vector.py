from ..repositories.vector import VectorRepository
from ..repositories.qdrant import QdrantVectorRepository
from qdrant_client import QdrantClient


def get_vector_repository() -> VectorRepository:
    client = QdrantClient(url="http://localhost:6333")
    return QdrantVectorRepository(client)
