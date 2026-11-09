from uuid import UUID

from sqlalchemy import ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class DocumentKnowledgeGraphModel(Base):
    __tablename__ = "document_knowledge_graphs"

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    ontology_version: Mapped[str]
    asserted_turtle: Mapped[str] = mapped_column(Text)
