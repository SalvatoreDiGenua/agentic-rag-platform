from fastapi import Depends
from ..dependencies.embedding import get_embedding_service
from ..services.embedding import EmbeddingService
from ..services.chunking import ChunkingService
from langchain_text_splitters import RecursiveCharacterTextSplitter


def get_chunking_service(
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> ChunkingService:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=100,
    )

    return ChunkingService(splitter, embedding_service)
