"""Collection state, immutable ontology versions and durable leased work."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class CollectionModel(Base):
    __tablename__ = "collections"
    __table_args__ = (
        CheckConstraint(
            "name_source IN ('manual','automatic')", name="ck_collection_name_source"
        ),
        *(
            CheckConstraint(
                f"{kind}_status IN ('idle','pending','processing','ready','failed')",
                name=f"ck_collection_{kind}_status",
            )
            for kind in ("metadata", "ontology", "reindex")
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    keywords: Mapped[list[str]] = mapped_column(JSONB, default=list)
    name_source: Mapped[str] = mapped_column(default="automatic")
    manual_fields: Mapped[list[str]] = mapped_column(JSONB, default=list)
    metadata_status: Mapped[str] = mapped_column(default="idle")
    metadata_error: Mapped[str | None] = mapped_column(Text)
    ontology_status: Mapped[str] = mapped_column(default="idle")
    ontology_error: Mapped[str | None] = mapped_column(Text)
    reindex_status: Mapped[str] = mapped_column(default="idle")
    reindex_error: Mapped[str | None] = mapped_column(Text)
    # La chiave esterna viene creata a parte perché ogni versione dell'ontologia punta a
    # sua volta alla collezione.
    active_ontology_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(
            "collection_ontologies.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_collection_active_ontology",
        ),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )


# L'indice parziale ammette una sola versione approvata per collezione, lasciando
# consultabili le altre.
class CollectionOntologyModel(Base):
    __tablename__ = "collection_ontologies"
    __table_args__ = (
        UniqueConstraint(
            "collection_id", "version", name="uq_collection_ontology_version"
        ),
        CheckConstraint("version > 0", name="ck_collection_ontology_version"),
        CheckConstraint(
            "status IN ('draft','approved','superseded','rejected','failed')",
            name="ck_collection_ontology_status",
        ),
        Index(
            "uq_collection_ontology_approved",
            "collection_id",
            unique=True,
            postgresql_where=text("status = 'approved'"),
            sqlite_where=text("status = 'approved'"),
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    collection_id: Mapped[UUID] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int]
    status: Mapped[str] = mapped_column(default="draft")
    schema_json: Mapped[dict] = mapped_column(JSONB)
    turtle: Mapped[str] = mapped_column(Text)
    generation_metadata: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )


# Un solo job per tipo e collezione permette di sostituire il lavoro in coda con una
# nuova revisione.
class CollectionJobModel(Base):
    __tablename__ = "collection_jobs"
    __table_args__ = (
        UniqueConstraint("collection_id", "kind", name="uq_collection_job_kind"),
        CheckConstraint(
            "kind IN ('metadata','ontology','reindex')", name="ck_collection_job_kind"
        ),
        CheckConstraint(
            "status IN ('pending','processing','ready','failed')",
            name="ck_collection_job_status",
        ),
        Index("ix_collection_jobs_claim", "status", "available_at"),
        CheckConstraint("attempts >= 0", name="ck_collection_job_attempts"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    collection_id: Mapped[UUID] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending")
    revision: Mapped[UUID] = mapped_column(default=uuid4)
    lease_token: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP")
    )
    attempts: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
