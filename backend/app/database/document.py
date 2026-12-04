from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..constants import VECTOR_DIMENSIONS
from .base import Base

if TYPE_CHECKING:
    from .conversation import ConversationMessageChunkModel


# Il PDF originale conserva il legame con le pagine e i frammenti indicizzati.
class DocumentModel(Base):
    __tablename__ = "documents"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(nullable=False)
    collection_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), index=True
    )
    embedding_model: Mapped[str | None] = mapped_column()
    content: Mapped[bytes] = mapped_column(nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=sql_text("CURRENT_TIMESTAMP"),
        nullable=False,
    )

    pages: Mapped[list["DocumentPageModel"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
    )


class DocumentPageModel(Base):
    __tablename__ = "document_pages"

    __table_args__ = (
        Index("ix_document_pages_document_id", "document_id"),
        UniqueConstraint(
            "document_id",
            "page_number",
            name="uq_document_pages_document_page",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        nullable=False,
    )
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    page_number: Mapped[int] = mapped_column(nullable=False)
    text: Mapped[str] = mapped_column(nullable=False)

    document: Mapped["DocumentModel"] = relationship(
        back_populates="pages",
    )

    chunks: Mapped[list["DocumentChunkModel"]] = relationship(
        back_populates="page",
        cascade="all, delete-orphan",
    )


class DocumentChunkModel(Base):
    __tablename__ = "document_chunks"

    __table_args__ = (
        Index("ix_document_chunks_page_id", "page_id"),
        UniqueConstraint(
            "page_id",
            "chunk_index",
            name="uq_document_chunks_page_index",
        ),
        # Indice per la ricerca vettoriale approssimata (coseno). Senza indice
        # Postgres confronta la query con tutti i chunk; con HNSW no.
        Index(
            "ix_document_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        # La ricerca lessicale indicizza gli stessi frammenti foglia di quella vettoriale.
        Index(
            "ix_document_chunks_text_fts",
            sql_text("to_tsvector('simple', text)"),
            postgresql_using="gin",
            postgresql_where=sql_text("embedding IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        nullable=False,
        server_default=sql_text("uuidv4()"),
    )
    page_id: Mapped[UUID] = mapped_column(
        ForeignKey("document_pages.id", ondelete="CASCADE"),
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(nullable=False)
    text: Mapped[str] = mapped_column(nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(VECTOR_DIMENSIONS))
    # Il genitore fornisce un passaggio più ampio da recuperare come contesto.
    parent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="SET NULL"), index=True
    )
    source_spans: Mapped[list[dict[str, str | int]]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=sql_text("'[]'::jsonb"),
    )

    page: Mapped["DocumentPageModel"] = relationship(
        back_populates="chunks",
    )

    message_links: Mapped[list["ConversationMessageChunkModel"]] = relationship(
        back_populates="chunk",
        passive_deletes=True,
    )
