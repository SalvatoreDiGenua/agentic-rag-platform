from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..models.conversation import MessageRole
from .base import Base

if TYPE_CHECKING:
    from .document import DocumentChunkModel

# Il tipo di agente è facoltativo per compatibilità con lo storico e si applica ai soli
# messaggi dell'assistente.
MESSAGE_AGENT_TYPE_CHECK = "agent_type IS NULL OR (role = 'assistant' AND agent_type IN ('langchain', 'langgraph'))"


class ConversationModel(Base):
    __tablename__ = "conversations"
    collection_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), index=True
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        nullable=False,
        server_default=text("uuidv4()"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        nullable=False,
    )

    messages: Mapped[list["ConversationMessageModel"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ConversationMessageModel.created_at",
    )

    routing_decision: Mapped["ConversationRoutingDecisionModel | None"] = relationship(
        lazy="selectin", cascade="all, delete-orphan", passive_deletes=True
    )


# La decisione di instradamento resta associata alla conversazione per rendere
# verificabile la scelta iniziale.
class ConversationRoutingDecisionModel(Base):
    __tablename__ = "conversation_routing_decisions"

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    details: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        nullable=False,
    )


class ConversationMessageModel(Base):
    __tablename__ = "conversation_messages"

    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant')",
            name="ck_conversation_message_role",
        ),
        CheckConstraint(
            MESSAGE_AGENT_TYPE_CHECK, name="ck_conversation_message_agent_type"
        ),
        Index("ix_conversation_messages_conversation_id", "conversation_id"),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        nullable=False,
        server_default=text("uuidv4()"),
    )

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )

    role: Mapped[MessageRole] = mapped_column(nullable=False)
    content: Mapped[str] = mapped_column(nullable=False)
    verification_status: Mapped[str | None] = mapped_column(Text)
    agent_type: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        nullable=False,
    )

    conversation: Mapped["ConversationModel"] = relationship(
        back_populates="messages",
    )

    chunk_links: Mapped[list["ConversationMessageChunkModel"]] = relationship(
        back_populates="message",
        cascade="all, delete-orphan",
    )

    tool_trace: Mapped["ConversationMessageToolTraceModel | None"] = relationship(
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ConversationMessageToolTraceModel(Base):
    __tablename__ = "conversation_message_tool_traces"

    message_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversation_messages.id", ondelete="CASCADE"),
        primary_key=True,
    )
    steps: Mapped[list[dict[str, str | None]]] = mapped_column(JSONB, nullable=False)


# La relazione conserva il punteggio della fonte nel singolo messaggio, anche se il
# frammento viene citato più volte.
class ConversationMessageChunkModel(Base):
    __tablename__ = "conversation_message_chunks"

    __table_args__ = (Index("ix_conversation_message_chunks_chunk_id", "chunk_id"),)

    message_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversation_messages.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    )
    chunk_id: Mapped[UUID] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    )
    score: Mapped[float] = mapped_column(nullable=False)

    message: Mapped["ConversationMessageModel"] = relationship(
        back_populates="chunk_links",
    )
    chunk: Mapped["DocumentChunkModel"] = relationship(
        back_populates="message_links",
    )
