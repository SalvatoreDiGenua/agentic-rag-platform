import re
from uuid import UUID

from sqlalchemy import Select, func, literal, literal_column, select, text
from sqlalchemy.orm import Session

from ...database.document import (
    DocumentChunkModel,
    DocumentModel,
    DocumentPageModel,
)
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
from ..collection import CollectionRepository
from .repository import DocumentRepository

_IDENTIFIER = re.compile(
    r"(?<![\w.-])(?:[A-Za-z][A-Za-z0-9]*[-.]\d[A-Za-z0-9]*"
    r"(?:[-.][A-Za-z0-9]+)*|[A-Z]{2,10})(?![\w-]|\.\w)"
)
_WEBSEARCH_SYNTAX = re.compile(r'"|(?<!\S)-\S|\bOR\b', re.IGNORECASE)


class PostgresDocumentRepository(DocumentRepository):
    def __init__(
        self,
        session: Session,
        *,
        collection_id: UUID | None = None,
        scoped: bool = False,
        auto_graph_index: bool = False,
        embedding_model: str | None = None,
    ):
        self.session = session
        self.collection_id = collection_id
        self.scoped = scoped
        self.auto_graph_index = auto_graph_index
        self.embedding_model = embedding_model

    # Con il filtro attivo, collection_id=None seleziona i documenti senza collezione.
    def _scope(self, query):
        return (
            query.where(DocumentModel.collection_id == self.collection_id)
            if self.scoped
            else query
        )

    # Il confronto vettoriale usa soltanto gli embedding compatibili con il modello
    # configurato.
    def _vector_scope(self, query):
        query = self._scope(query)
        if self.embedding_model is not None:
            query = query.where(DocumentModel.embedding_model == self.embedding_model)
        return query

    def get(self, document_id: UUID) -> Document | None:
        query = self._scope(
            select(DocumentModel).where(DocumentModel.id == document_id)
        )

        document_model = self.session.scalar(query)
        if document_model is None:
            return None

        return self._to_domain_document(document_model)

    def insert(
        self,
        document: Document,
        document_pages: DocumentPages,
        document_chunks: DocumentChunks,
        *,
        commit: bool = True,
    ) -> Document:
        document_model = DocumentModel(
            id=document.id,
            name=document.name,
            content=document.content,
            uploaded_at=document.uploaded_at,
            collection_id=document.collection_id,
            embedding_model=self.embedding_model,
        )

        try:
            if self.scoped and document.collection_id != self.collection_id:
                raise ValueError("Document must belong to the selected collection")
            if document.collection_id is not None:
                # Lock and enqueue before flushing the document: FK locks must
                # follow the collection lock used by approval and deletion.
                CollectionRepository(self.session).stage_upload(
                    document.collection_id, auto_graph_index=self.auto_graph_index
                )
            pages = {
                page.id: page
                for page in document_pages
                if page.document_id == document.id
            }
            parents: list[DocumentChunkModel] = []
            leaves: list[DocumentChunkModel] = []
            for chunk in document_chunks:
                model = self._chunk_model(chunk, pages)
                if chunk.embedding is None:
                    if chunk.id is None or chunk.parent_id is not None:
                        raise ValueError(
                            "A parent chunk must have its own ID and no parent."
                        )
                    parents.append(model)
                else:
                    leaves.append(model)

            parent_ids = {parent.id for parent in parents}
            if any(
                leaf.parent_id is not None and leaf.parent_id not in parent_ids
                for leaf in leaves
            ):
                raise ValueError(
                    "The parent and chunk must belong to the uploaded document."
                )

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
            # I frammenti genitori devono esistere prima di salvare i figli che li
            # referenziano.
            if parents:
                self.session.add_all(parents)
                self.session.flush()
            self.session.add_all(leaves)
            self.session.flush()
            self.session.refresh(document_model)
            saved_document = self._to_domain_document(document_model)
            if commit:
                self.session.commit()
        except Exception:
            if commit:
                self.session.rollback()
            raise

        return saved_document

    @staticmethod
    def _chunk_model(
        chunk: DocumentChunk, pages: dict[UUID, DocumentPage]
    ) -> DocumentChunkModel:
        if chunk.page_id not in pages:
            raise ValueError("The chunk page must belong to the uploaded document.")
        if chunk.source_spans and chunk.source_spans[0].page_id != chunk.page_id:
            raise ValueError("The chunk page must match its first source span.")
        for span in chunk.source_spans:
            page = pages.get(span.page_id)
            if page is None or not span.matches_page(page):
                raise ValueError(
                    "The chunk source must match the indexed page excerpt."
                )

        return DocumentChunkModel(
            id=chunk.id,
            page_id=chunk.page_id,
            chunk_index=chunk.chunk_index,
            text=chunk.text,
            embedding=chunk.embedding,
            parent_id=chunk.parent_id,
            source_spans=[span.model_dump(mode="json") for span in chunk.source_spans],
        )

    def delete(self, document_id: UUID) -> bool:
        document_model = self.session.scalar(
            self._scope(select(DocumentModel).where(DocumentModel.id == document_id))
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
                DocumentChunkModel.id.label("chunk_id"),
                DocumentChunkModel.embedding.label("vector"),
            )
            .select_from(DocumentChunkModel)
            .join(DocumentPageModel, DocumentChunkModel.page_id == DocumentPageModel.id)
            .join(DocumentModel, DocumentPageModel.document_id == DocumentModel.id)
            .where(DocumentChunkModel.embedding.is_not(None))
            .order_by(
                DocumentModel.name.asc(),
                DocumentPageModel.page_number.asc(),
                DocumentChunkModel.chunk_index.asc(),
            )
        )

        rows = self.session.execute(self._vector_scope(query)).mappings().all()
        return [
            DocumentVector(
                document_id=row["document_id"],
                document_name=row["document_name"],
                page_number=row["page_number"],
                chunk_index=row["chunk_index"],
                chunk_id=row["chunk_id"],
                vector=row["vector"],
            )
            for row in rows
        ]

    def search(
        self, embedding: list[float], top_k: int, score_threshold: float
    ) -> DocumentRetrievedChunks:
        self.configure_vector_search()
        hits = self.vector_candidates(embedding, top_k, score_threshold).subquery()
        query = (
            self._scope(self._retrieved_chunks_query(hits.c.score))
            .join(hits, hits.c.chunk_id == DocumentChunkModel.id)
            .order_by(hits.c.score.desc())
        )
        return self._read_retrieved_chunks(query)

    def configure_vector_search(self) -> None:
        if self.scoped or self.embedding_model is not None:
            # Iterative HNSW scans replenish candidates rejected by the SQL scope.
            self.session.execute(text("SET LOCAL hnsw.iterative_scan = 'strict_order'"))
            self.session.execute(text("SET LOCAL hnsw.ef_search = 100"))

    def vector_candidates(
        self, embedding: list[float], top_k: int, score_threshold: float
    ) -> Select:
        distance = DocumentChunkModel.embedding.cosine_distance(embedding)
        score = (1 - distance).label("score")
        return (
            self._vector_scope(
                select(DocumentChunkModel.id.label("chunk_id"), score)
                .join(
                    DocumentPageModel,
                    DocumentChunkModel.page_id == DocumentPageModel.id,
                )
                .join(DocumentModel, DocumentPageModel.document_id == DocumentModel.id)
            )
            .where(DocumentChunkModel.embedding.is_not(None), score >= score_threshold)
            .order_by(distance.asc())
            .limit(top_k)
        )

    def search_lexical(self, query: str, top_k: int) -> DocumentRetrievedChunks:
        if not query.strip():
            return []

        # Configurazione e filtro sulle foglie coincidono con l'indice GIN definito
        # nello schema.
        config = literal_column("'simple'")
        terms = func.websearch_to_tsquery(config, query)
        if not _WEBSEARCH_SYNTAX.search(query):
            identifiers = list(dict.fromkeys(_IDENTIFIER.findall(query)))[:8]
            if identifiers and identifiers != [query.strip()]:
                # Natural-language questions can name an exact code without
                # sharing the surrounding words in its source passage.
                alternatives = func.websearch_to_tsquery(
                    config, " OR ".join(identifiers)
                )
                terms = terms.bool_op("||")(alternatives)
        document = func.to_tsvector(config, DocumentChunkModel.text)
        score = func.ts_rank_cd(document, terms).label("score")
        statement = (
            self._scope(self._retrieved_chunks_query(score))
            .where(
                DocumentChunkModel.embedding.is_not(None),
                document.bool_op("@@")(terms),
            )
            .order_by(score.desc(), DocumentChunkModel.id)
            .limit(top_k)
        )
        return self._read_retrieved_chunks(statement)

    def get_parent_chunks(
        self, parent_ids: list[UUID]
    ) -> dict[UUID, DocumentRetrievedChunk]:
        return self._lookup_retrieved_chunks(parent_ids, parents_only=True)

    def get_retrieved_chunks(
        self, chunk_ids: list[UUID]
    ) -> dict[UUID, DocumentRetrievedChunk]:
        return self._lookup_retrieved_chunks(chunk_ids)

    def _lookup_retrieved_chunks(
        self, chunk_ids: list[UUID], *, parents_only: bool = False
    ) -> dict[UUID, DocumentRetrievedChunk]:
        if not chunk_ids:
            return {}
        query = self._scope(
            self._retrieved_chunks_query(literal(0.0).label("score"))
        ).where(DocumentChunkModel.id.in_(chunk_ids))
        if parents_only:
            query = query.where(DocumentChunkModel.embedding.is_(None))
        return {chunk.chunk_id: chunk for chunk in self._read_retrieved_chunks(query)}

    def _read_retrieved_chunks(self, query: Select) -> DocumentRetrievedChunks:
        return [
            DocumentRetrievedChunk.model_validate(row)
            for row in self.session.execute(query).mappings()
        ]

    @staticmethod
    def _retrieved_chunks_query(score):
        return (
            select(
                DocumentModel.id.label("document_id"),
                DocumentModel.name.label("document_name"),
                DocumentPageModel.id.label("page_id"),
                DocumentPageModel.page_number.label("page_number"),
                DocumentChunkModel.id.label("chunk_id"),
                DocumentChunkModel.text.label("text"),
                DocumentChunkModel.parent_id,
                DocumentChunkModel.source_spans,
                score,
            )
            .select_from(DocumentChunkModel)
            .join(
                DocumentPageModel,
                DocumentChunkModel.page_id == DocumentPageModel.id,
            )
            .join(
                DocumentModel,
                DocumentPageModel.document_id == DocumentModel.id,
            )
        )

    def list_documents(self) -> DocumentSummaries:
        query = (
            select(
                DocumentModel.id,
                DocumentModel.name,
                DocumentModel.uploaded_at,
                DocumentModel.collection_id,
                func.count(DocumentPageModel.id).label("page_count"),
            )
            .select_from(DocumentModel)
            .outerjoin(
                DocumentPageModel,
                DocumentPageModel.document_id == DocumentModel.id,
            )
            .group_by(
                DocumentModel.id,
                DocumentModel.name,
                DocumentModel.uploaded_at,
                DocumentModel.collection_id,
            )
            .order_by(DocumentModel.uploaded_at.desc())
        )

        rows = self.session.execute(self._scope(query)).mappings().all()
        return [
            DocumentSummary(
                id=row["id"],
                name=row["name"],
                uploaded_at=row["uploaded_at"],
                page_count=row["page_count"],
                collection_id=row["collection_id"],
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

        row = self.session.execute(self._scope(query)).mappings().one_or_none()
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
        query = self._scope(
            select(DocumentPageModel)
            .join(DocumentModel)
            .where(DocumentPageModel.id == page_id)
        )

        document_page_model = self.session.scalar(query)
        if document_page_model is None:
            return None

        return self._to_domain_document_page(document_page_model)

    def get_document_chunk(self, chunk_id: UUID) -> DocumentChunk | None:
        query = self._scope(
            select(DocumentChunkModel)
            .join(DocumentPageModel)
            .join(DocumentModel)
            .where(DocumentChunkModel.id == chunk_id)
        )

        document_chunk_model = self.session.scalar(query)
        if document_chunk_model is None:
            return None

        return self._to_domain_document_chunk(document_chunk_model)

    def _to_domain_document(self, document_model: DocumentModel) -> Document:
        return Document(
            id=document_model.id,
            name=document_model.name,
            content=document_model.content,
            uploaded_at=document_model.uploaded_at,
            collection_id=document_model.collection_id,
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
            parent_id=document_chunk_model.parent_id,
            source_spans=document_chunk_model.source_spans,
        )
