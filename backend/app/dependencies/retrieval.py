from fastapi import Depends
from ..services.retrieval import RetrievalService
from ..services.embedding import EmbeddingService
from ..repositories.vector import VectorRepository
from .embedding import get_embedding_service
from .vector import get_vector_repository


def get_retrieval_service(
    embedding_service: EmbeddingService = Depends(get_embedding_service),
    vector_repository: VectorRepository = Depends(get_vector_repository),
) -> RetrievalService:
    return RetrievalService(
        embedding_service=embedding_service, vector_repository=vector_repository
    )
