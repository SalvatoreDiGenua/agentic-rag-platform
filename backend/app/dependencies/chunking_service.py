from ..services.chunking_service import ChunkingService
from langchain_text_splitters import RecursiveCharacterTextSplitter


def get_chunking_service() -> ChunkingService:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=100,
    )

    return ChunkingService(splitter)
