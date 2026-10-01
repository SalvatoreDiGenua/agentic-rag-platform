from .vector import VectorRepository
from ..models.document import DocumentChunksEmbedding
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, UpdateResult
import uuid


class QdrantVectorRepository(VectorRepository):
    def __init__(self, client: QdrantClient, collection_name: str):
        self.client = client
        self.collection_name = collection_name

    def insert(self, embeddings: DocumentChunksEmbedding) -> UpdateResult:  # type: ignore
        vector_points: list[PointStruct] = []
        for embedding in embeddings:
            payload: dict[str, str | int] = {
                "document_name": embedding.chunk.document_name,
                "page_number": embedding.chunk.page_number,
                "chunk_index": embedding.chunk.chunk_index,
                "text": embedding.chunk.text,
            }
            vector_points.append(
                PointStruct(
                    id=str(uuid.uuid4()),
                    vector=embedding.embedding,
                    payload=payload,
                )
            )
        return self.client.upsert(
            collection_name=self.collection_name, points=vector_points
        )
