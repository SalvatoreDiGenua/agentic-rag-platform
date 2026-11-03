from ..models.document import DocumentPages, DocumentChunk, DocumentChunks
from ..services.embedding import EmbeddingService
from langchain_text_splitters import RecursiveCharacterTextSplitter
from ..constants import EMBED_BATCH_SIZE


class ChunkingService:

    def __init__(
        self,
        splitter: RecursiveCharacterTextSplitter,
        embedding_service: EmbeddingService,
    ):
        self.splitter = splitter
        self.embedding_service = embedding_service

    def chunk(self, document_pages: DocumentPages) -> DocumentChunks:
        # 1) prima si spezzano tutte le pagine, 2) poi si calcolano gli
        # embedding di tutti i chunk in un unico batch.
        pending: list[tuple[int, int, str]] = []  # (indice pagina, indice chunk, testo)
        for page_index, page in enumerate(document_pages):
            for chunk_index, text in enumerate(self.splitter.split_text(page.text)):
                pending.append((page_index, chunk_index, text))

        # Keep model inference bounded: large PDF corpora can have thousands
        # of chunks, and one unbounded embedding batch may exhaust memory.
        embeddings: list[list[float]] = []
        for start in range(0, len(pending), EMBED_BATCH_SIZE):
            batch = pending[start:start + EMBED_BATCH_SIZE]
            embeddings.extend(
                self.embedding_service.embed_many([text for _, _, text in batch])
            )

        return [
            DocumentChunk(
                id=None,
                page_id=document_pages[page_index].id,
                chunk_index=chunk_index,
                text=text,
                embedding=embedding,
            )
            for (page_index, chunk_index, text), embedding in zip(pending, embeddings, strict=True)
        ]
