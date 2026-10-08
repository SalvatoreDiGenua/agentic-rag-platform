from .repository import DocumentRepository
from ...models.document import (
    DocumentChunksEmbedding,
    DocumentRetrievedChunk,
    DocumentRetrievedChunks,
    DocumentVector,
    DocumentVectors,
)
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams
from uuid import UUID, uuid4


class QdrantVectorRepository(DocumentRepository):
    def __init__(
        self,
        client: QdrantClient,
        collection_name: str,
        vector_size: int,
    ):
        self.client = client
        self.collection_name = collection_name
        self.vector_size = vector_size

        self.__ensure_collection()

    def __ensure_collection(self) -> None:
        if self.client.collection_exists(self.collection_name):
            return

        self.client.create_collection(
            collection_name=self.collection_name,
            vectors_config=VectorParams(
                size=self.vector_size,
                distance=Distance.COSINE,
            ),
        )

    def insert(self, embeddings: DocumentChunksEmbedding) -> None:
        vector_points: list[PointStruct] = []

        for embedding in embeddings:
            payload: dict[str, str | int | UUID | None] = {
                "document_id": embedding.chunk.document_id,
                "document_name": embedding.chunk.document_name,
                "page_number": embedding.chunk.page_number,
                "chunk_index": embedding.chunk.chunk_index,
                "text": embedding.chunk.text,
            }

            vector_points.append(
                PointStruct(
                    id=str(uuid4()),
                    vector=embedding.embedding,
                    payload=payload,
                )
            )

        self.client.upsert(
            collection_name=self.collection_name,
            points=vector_points,
        )

    def search(
        self, embedding: list[float], top_k: int, score_threshold: float
    ) -> DocumentRetrievedChunks:
        document_retrieved_chunks: DocumentRetrievedChunks = []

        result = self.client.query_points(
            collection_name=self.collection_name,
            query=embedding,
            limit=top_k,
            score_threshold=score_threshold,
            with_payload=True,
            with_vectors=False,
        )

        for point in result.points:
            if point.payload is None:
                continue

            document_retrieved_chunks.append(
                DocumentRetrievedChunk(
                    document_id=point.payload.get("document_id"),  # type: ignore
                    document_name=str(point.payload.get("document_name")),
                    text=str(point.payload.get("text")),
                    page_number=int(point.payload.get("page_number")),  # type: ignore
                    chunk_index=int(point.payload.get("chunk_index")),  # type: ignore
                    score=point.score,
                )
            )

        return document_retrieved_chunks

    def get_all_vector(self) -> DocumentVectors:
        document_vectors: DocumentVectors = []
        offset = None

        while True:
            points, next_offset = self.client.scroll(
                collection_name=self.collection_name,
                offset=offset,
                with_payload=True,
                with_vectors=True,
            )

            for point in points:
                if point.payload is None or point.vector is None:
                    continue

                document_vectors.append(
                    DocumentVector(
                        document_id=point.payload.get("document_id"),  # type: ignore
                        document_name=str(point.payload.get("document_name")),
                        page_number=int(point.payload.get("page_number")),  # type: ignore
                        chunk_index=int(point.payload.get("chunk_index")),  # type: ignore
                        vector=list(point.vector),  # type: ignore
                    )
                )

            if next_offset is None:
                break

            offset = next_offset

        return document_vectors
