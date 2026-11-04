from uuid import UUID
from sqlalchemy import func, select
from ...database.document import DocumentChunkModel, DocumentModel, DocumentPageModel
from ...models.document import (
    Document,
    DocumentChunk,
    DocumentChunks,
    DocumentPage,
    DocumentPageDetails,
    DocumentPages,
    DocumentRetrievedChunk,
    DocumentRetrievedChunks,
    DocumentSummaries,
    DocumentSummary,
    DocumentVector,
    DocumentVectors,
)
from .repository import DocumentRepository
from sqlalchemy.orm import Session


class PostgresDocumentRepository(DocumentRepository):
    def __init__(self, session: Session):
        self.session = session

    def get(self, document_id: UUID) -> Document | None:
        query = select(DocumentModel).where(DocumentModel.id == document_id)

        document_model = self.session.scalar(query)
        if document_model is None:
            return None

        return self._to_domain_document(document_model)

    def insert(
        self,
        document: Document,
        document_pages: DocumentPages,
        document_chunks: DocumentChunks,
    ) -> Document:
        document_model = DocumentModel(
            id=document.id,
            name=document.name,
            content=document.content,
            uploaded_at=document.uploaded_at,
        )

        try:
            self.session.add(document_model)
            self.session.add_all(
                DocumentPageModel(
                    id=page.id,
                    document_id=page.document_id,
                    page_number=page.page_number,
                    text=page.text,
                )
                for page in document_pages
            )
            self.session.add_all(
                DocumentChunkModel(
                    id=chunk.id,
                    page_id=chunk.page_id,
                    chunk_index=chunk.chunk_index,
                    text=chunk.text,
                    embedding=chunk.embedding,
                )
                for chunk in document_chunks
            )
            self.session.flush()
            self.session.refresh(document_model)
            saved_document = self._to_domain_document(document_model)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise

        return saved_document

    def delete(self, document_id: UUID) -> bool:
        document_model = self.session.get(
            entity=DocumentModel,
            ident=document_id,
        )
        if document_model is None:
            return False

        self.session.delete(document_model)
        self.session.commit()

        return True

    def get_all_vector(self) -> DocumentVectors:
        query = (
            select(
                DocumentModel.id.label("document_id"),
                DocumentModel.name.label("document_name"),
                DocumentPageModel.page_number.label("page_number"),
                DocumentChunkModel.chunk_index.label("chunk_index"),
                DocumentChunkModel.embedding.label("vector"),
            )
            .select_from(DocumentChunkModel)
            .join(DocumentPageModel, DocumentChunkModel.page_id == DocumentPageModel.id)
            .join(DocumentModel, DocumentPageModel.document_id == DocumentModel.id)
            .order_by(
                DocumentModel.name.asc(),
                DocumentPageModel.page_number.asc(),
                DocumentChunkModel.chunk_index.asc(),
            )
        )

        rows = self.session.execute(query).mappings().all()
        return [
            DocumentVector(
                document_id=row["document_id"],
                document_name=row["document_name"],
                page_number=row["page_number"],
                chunk_index=row["chunk_index"],
                vector=row["vector"],
            )
            for row in rows
        ]

    def search(
        self, embedding: list[float], top_k: int, score_threshold: float
    ) -> DocumentRetrievedChunks:
        distance = DocumentChunkModel.embedding.cosine_distance(embedding)
        score = (1 - distance).label("score")
        query = (
            select(
                DocumentModel.id.label("document_id"),
                DocumentModel.name.label("document_name"),
                DocumentPageModel.id.label("page_id"),
                DocumentPageModel.page_number.label("page_number"),
                DocumentChunkModel.id.label("chunk_id"),
                DocumentChunkModel.text.label("text"),
                score,
            )
            .select_from(DocumentChunkModel)
            .join(  # I will get page of chunk
                DocumentPageModel,
                DocumentChunkModel.page_id == DocumentPageModel.id,
            )
            .join(  # I will get document of page
                DocumentModel,
                DocumentPageModel.document_id == DocumentModel.id,
            )
            .where(score >= score_threshold)
            .order_by(distance.asc())
            .limit(top_k)
        )

        rows = self.session.execute(query).mappings().all()
        chunks = [
            DocumentRetrievedChunk(
                document_id=row["document_id"],
                document_name=row["document_name"],
                page_id=row["page_id"],
                page_number=row["page_number"],
                chunk_id=row["chunk_id"],
                text=row["text"],
                score=row["score"],
            )
            for row in rows
        ]

        return chunks

    def list_documents(self) -> DocumentSummaries:
        query = (
            select(
                DocumentModel.id,
                DocumentModel.name,
                DocumentModel.uploaded_at,
                func.count(DocumentPageModel.id).label("page_count"),
            )
            .select_from(DocumentModel)
            .outerjoin(
                DocumentPageModel,
                DocumentPageModel.document_id == DocumentModel.id,
            )
            .group_by(DocumentModel.id, DocumentModel.name, DocumentModel.uploaded_at)
            .order_by(DocumentModel.uploaded_at.desc())
        )

        rows = self.session.execute(query).mappings().all()
        return [
            DocumentSummary(
                id=row["id"],
                name=row["name"],
                uploaded_at=row["uploaded_at"],
                page_count=row["page_count"],
            )
            for row in rows
        ]

    def get_page_details(self, page_id: UUID) -> DocumentPageDetails | None:
        query = (
            select(
                DocumentModel.id.label("document_id"),
                DocumentModel.name.label("document_name"),
                DocumentPageModel.id.label("page_id"),
                DocumentPageModel.page_number.label("page_number"),
                DocumentPageModel.text.label("text"),
            )
            .select_from(DocumentPageModel)
            .join(DocumentModel, DocumentPageModel.document_id == DocumentModel.id)
            .where(DocumentPageModel.id == page_id)
        )

        row = self.session.execute(query).mappings().one_or_none()
        if row is None:
            return None

        return DocumentPageDetails(
            document_id=row["document_id"],
            document_name=row["document_name"],
            page_id=row["page_id"],
            page_number=row["page_number"],
            text=row["text"],
        )

    def get_document_page(self, page_id: UUID) -> DocumentPage | None:
        query = select(DocumentPageModel).where(DocumentPageModel.id == page_id)

        document_page_model = self.session.scalar(query)
        if document_page_model is None:
            return None

        return self._to_domain_document_page(document_page_model)

    def __insert_document_page(self, document_page: DocumentPage) -> DocumentPage:
        document_page_model = DocumentPageModel(
            id=document_page.id,
            document_id=document_page.document_id,
            page_number=document_page.page_number,
            text=document_page.text,
        )

        self.session.add(document_page_model)
        self.session.flush()
        self.session.refresh(document_page_model)

        return self._to_domain_document_page(document_page_model)

    def get_document_chunk(self, chunk_id: UUID) -> DocumentChunk | None:
        query = select(DocumentChunkModel).where(DocumentChunkModel.id == chunk_id)

        document_chunk_model = self.session.scalar(query)
        if document_chunk_model is None:
            return None

        return self._to_domain_document_chunk(document_chunk_model)

    def __insert_document_chunk(self, document_chunk: DocumentChunk) -> DocumentChunk:
        document_chunk_model = DocumentChunkModel(
            id=document_chunk.id,
            page_id=document_chunk.page_id,
            chunk_index=document_chunk.chunk_index,
            text=document_chunk.text,
            embedding=document_chunk.embedding,
        )

        self.session.add(document_chunk_model)
        self.session.flush()
        self.session.refresh(document_chunk_model)

        return self._to_domain_document_chunk(document_chunk_model)

    def _to_domain_document(self, document_model: DocumentModel) -> Document:
        return Document(
            id=document_model.id,
            name=document_model.name,
            content=document_model.content,
            uploaded_at=document_model.uploaded_at,
        )

    def _to_domain_document_page(
        self, document_page_model: DocumentPageModel
    ) -> DocumentPage:
        return DocumentPage(
            id=document_page_model.id,
            document_id=document_page_model.document_id,
            page_number=document_page_model.page_number,
            text=document_page_model.text,
        )

    def _to_domain_document_chunk(
        self, document_chunk_model: DocumentChunkModel
    ) -> DocumentChunk:
        return DocumentChunk(
            id=document_chunk_model.id,
            page_id=document_chunk_model.page_id,
            chunk_index=document_chunk_model.chunk_index,
            text=document_chunk_model.text,
            embedding=document_chunk_model.embedding,
        )
