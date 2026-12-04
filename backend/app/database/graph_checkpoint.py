"""Validated extraction candidates and retry accounting, never partial RDF."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


# La chiave distingue i checkpoint per versione dell'ontologia e formato di estrazione,
# oltre che per frammento.
class DocumentGraphExtractionCheckpointModel(Base):
    __tablename__ = "document_graph_extraction_checkpoints"

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    ontology_version: Mapped[str] = mapped_column(primary_key=True)
    extraction_format: Mapped[int] = mapped_column(primary_key=True)
    chunk_id: Mapped[UUID] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="CASCADE"), primary_key=True
    )
    payload: Mapped[dict] = mapped_column(JSONB)
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP")
    )


# Lo stato per documento consente di riprendere l'estrazione dai checkpoint compatibili
# dopo un'interruzione.
class DocumentGraphWorkModel(Base):
    __tablename__ = "document_graph_work"
    __table_args__ = (
        CheckConstraint("failure_count >= 0", name="ck_graph_work_failures"),
    )

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    ontology_version: Mapped[str]
    extraction_format: Mapped[int]
    extraction_model: Mapped[str | None]
    failure_count: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    completed_chunks: Mapped[int] = mapped_column(default=0)
    total_chunks: Mapped[int | None]
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )
