"""Durable, bounded-source vector-ingestion work; no partial document rows."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class DocumentIngestionJob(Base):
    __tablename__ = "document_ingestion_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','processing','ready','failed','cancelled')",
            name="ck_ingestion_status",
        ),
        CheckConstraint(
            "stage IN ('queued','extracting','chunking','embedding','persisting','complete')",
            name="ck_ingestion_stage",
        ),
        CheckConstraint(
            "attempts >= 0 AND completed_units >= 0 AND (total_units IS NULL OR total_units >= completed_units)",
            name="ck_ingestion_counters",
        ),
        Index("ix_ingestion_claim", "status", "available_at"),
        Index("ix_ingestion_scope_created", "collection_id", "created_at", "id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # La chiave di idempotenza permette di riconoscere una richiesta di caricamento
    # ripetuta.
    idempotency_key: Mapped[UUID] = mapped_column(unique=True)
    filename: Mapped[str] = mapped_column(Text)
    collection_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE")
    )
    source: Mapped[bytes | None] = mapped_column(LargeBinary)
    content_sha256: Mapped[str]
    document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(default="pending")
    stage: Mapped[str] = mapped_column(default="queued")
    completed_units: Mapped[int] = mapped_column(default=0)
    total_units: Mapped[int | None]
    attempts: Mapped[int] = mapped_column(default=0)
    # Revisione e token del lease distinguono i tentativi e impediscono a un worker
    # superato di pubblicare.
    revision: Mapped[UUID] = mapped_column(default=uuid4)
    lease_token: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP")
    )
    error_code: Mapped[str | None]
    error: Mapped[str | None] = mapped_column(Text)
    source_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    terminal_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )
