from uuid import UUID
from sqlalchemy import distinct, func, select
from ...database.document import DocumentChunkModel, DocumentModel, DocumentPageModel
from ...models.document import (
    Document,
    DocumentChunk,
    DocumentChunks,
    DocumentDetails,
    DocumentMetadata,
    DocumentPage,
    DocumentPageDetails,
    DocumentPages,
    DocumentRetrievedChunk,
    DocumentRetrievedChunks,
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

        self.session.add(document_model)

        for page in document_pages:
            self.__insert_document_page(page)

        for chunk in document_chunks:
            self.__insert_document_chunk(chunk)

        self.session.commit()
        self.session.refresh(document_model)

        return self._to_domain_document(document_model)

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

    def list_documents(
        self, limit: int = 20, name_filter: str | None = None
    ) -> list[DocumentMetadata]:
        """Return document metadata without loading PDF binaries."""
        page_count = func.count(distinct(DocumentPageModel.id)).label("page_count")
        chunk_count = func.count(distinct(DocumentChunkModel.id)).label("chunk_count")
        query = (
            select(
                DocumentModel.id,
                DocumentModel.name,
                DocumentModel.uploaded_at,
                page_count,
                chunk_count,
            )
            .select_from(DocumentModel)
            .outerjoin(
                DocumentPageModel, DocumentPageModel.document_id == DocumentModel.id
            )
            .outerjoin(
                DocumentChunkModel, DocumentChunkModel.page_id == DocumentPageModel.id
            )
            .group_by(DocumentModel.id, DocumentModel.name, DocumentModel.uploaded_at)
            .order_by(DocumentModel.uploaded_at.desc(), DocumentModel.name.asc())
        )
        if name_filter and name_filter.strip():
            query = query.where(DocumentModel.name.ilike(f"%{name_filter.strip()}%"))
        rows = (
            self.session.execute(query.limit(max(1, min(limit, 100)))).mappings().all()
        )
        return [
            DocumentMetadata(
                id=row["id"],
                name=row["name"],
                uploaded_at=row["uploaded_at"],
                page_count=row["page_count"],
                chunk_count=row["chunk_count"],
            )
            for row in rows
        ]

    def get_document_details(
        self, document_id: UUID, page_number: int | None = None
    ) -> DocumentDetails | None:
        """Return document structure; include page text only when requested."""
        document_query = select(
            DocumentModel.id,
            DocumentModel.name,
            DocumentModel.uploaded_at,
        ).where(DocumentModel.id == document_id)

        document_row = self.session.execute(document_query).mappings().one_or_none()
        if document_row is None:
            return None

        page_count = func.count(distinct(DocumentPageModel.id)).label("page_count")
        chunk_count = func.count(distinct(DocumentChunkModel.id)).label("chunk_count")
        summary_query = (
            select(page_count, chunk_count)
            .select_from(DocumentModel)
            .outerjoin(
                DocumentPageModel, DocumentPageModel.document_id == DocumentModel.id
            )
            .outerjoin(
                DocumentChunkModel, DocumentChunkModel.page_id == DocumentPageModel.id
            )
            .where(DocumentModel.id == document_id)
        )
        summary = self.session.execute(summary_query).mappings().one()

        page_columns = [
            DocumentPageModel.id.label("id"),
            DocumentPageModel.page_number.label("page_number"),
            func.count(DocumentChunkModel.id).label("chunk_count"),
        ]
        if page_number is not None:
            page_columns.append(DocumentPageModel.text.label("text"))

        pages_query = (
            select(*page_columns)
            .select_from(DocumentPageModel)
            .outerjoin(
                DocumentChunkModel, DocumentChunkModel.page_id == DocumentPageModel.id
            )
            .where(DocumentPageModel.document_id == document_id)
            .group_by(
                DocumentPageModel.id,
                DocumentPageModel.page_number,
                *([DocumentPageModel.text] if page_number is not None else []),
            )
            .order_by(DocumentPageModel.page_number.asc())
        )

        if page_number is not None:
            pages_query = pages_query.where(
                DocumentPageModel.page_number == page_number
            )

        pages = [
            DocumentPageDetails(
                id=row["id"],
                page_number=row["page_number"],
                chunk_count=row["chunk_count"],
                text=row.get("text"),
            )
            for row in self.session.execute(pages_query).mappings().all()
        ]
        return DocumentDetails(
            id=document_row["id"],
            name=document_row["name"],
            uploaded_at=document_row["uploaded_at"],
            page_count=summary["page_count"],
            chunk_count=summary["chunk_count"],
            pages=pages,
        )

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
                chunk_id=row["chunk_id"],
                text=row["text"],
                score=row["score"],
            )
            for row in rows
        ]

        return chunks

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
