from typing import Annotated

from fastapi import Depends

from ..services import embedding
from ..services.chunking import ChunkingService
from ..services.embedding import EmbeddingService


# Il tokenizer del modello di embedding permette di misurare i frammenti con il suo
# stesso conteggio.
def get_chunking_service(
    embedding_service: Annotated[
        EmbeddingService, Depends(embedding.get_embedding_service)
    ],
) -> ChunkingService:
    return ChunkingService(
        embedding_service, tokenizer_factory=embedding.get_embedding_tokenizer
    )
