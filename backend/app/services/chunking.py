from ..models.document import DocumentPages, DocumentChunk, DocumentChunks
from ..services.embedding import EmbeddingService
from langchain_text_splitters import RecursiveCharacterTextSplitter


class ChunkingService:

    def __init__(
        self,
        splitter: RecursiveCharacterTextSplitter,
        embedding_service: EmbeddingService,
    ):
        self.splitter = splitter
        self.embedding_service = embedding_service

    def chunk(self, document_pages: DocumentPages) -> DocumentChunks:
        document_chunks: DocumentChunks = []
        for page in document_pages:
            chunks = self.splitter.split_text(page.text)
            for chunk_index, chunk in enumerate(chunks):
                embedding = self.embedding_service.embed(chunk)
                document_chunks.append(
                    DocumentChunk(
                        id=None,
                        page_id=page.id,
                        chunk_index=chunk_index,
                        text=chunk,
                        embedding=embedding,
                    )
                )
        return document_chunks
