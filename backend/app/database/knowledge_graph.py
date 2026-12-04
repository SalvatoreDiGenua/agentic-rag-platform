from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


# Il grafo pubblicato registra la versione dell'ontologia usata per interpretare le
# triple del documento.
class DocumentKnowledgeGraphModel(Base):
    __tablename__ = "document_knowledge_graphs"

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    ontology_version: Mapped[str]
    asserted_turtle: Mapped[str] = mapped_column(Text)


# Lo stato dell'ultimo tentativo di indicizzazione è separato dai dati RDF pubblicati.
class GraphIndexAttemptModel(Base):
    __tablename__ = "document_graph_index_attempts"

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    attempt_id: Mapped[UUID]
    status: Mapped[str]
    ontology_version: Mapped[str]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    elapsed_seconds: Mapped[float | None]
    triple_count: Mapped[int | None]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
