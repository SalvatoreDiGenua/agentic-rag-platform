from ..models.document import DocumentPages, DocumentChunk, DocumentChunks
from langchain_text_splitters import RecursiveCharacterTextSplitter


class ChunkingService:

    def __init__(self, splitter: RecursiveCharacterTextSplitter):
        self.splitter = splitter

    def chunk(self, document_pages: DocumentPages) -> DocumentChunks:
        document_chunks: DocumentChunks = []
        for page in document_pages:
            chunks = self.splitter.split_text(page.text)
            for chunk_index, chunk in enumerate(chunks):
                document_chunks.append(
                    DocumentChunk(
                        document_id=page.document_id,
                        document_name=page.document_name,
                        page_number=page.page_number,
                        text=chunk,
                        chunk_index=chunk_index,
                    )
                )
        return document_chunks
