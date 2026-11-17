from typing import Annotated

from fastapi import Depends

from ..services.chunking import ChunkingService
from ..services.embedding import EmbeddingService
from .embedding import get_embedding_service


def get_chunking_service(
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
) -> ChunkingService:
    return ChunkingService.from_embedding(embedding_service)
