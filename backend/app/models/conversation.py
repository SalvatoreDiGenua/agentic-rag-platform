# I modelli conservano insieme ai messaggi le fonti recuperate, il risultato della
# verifica e le attività dell'agente.
from collections.abc import Iterator
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from ..models.document import DocumentRetrievedChunk, DocumentRetrievedChunks
from .agent_settings import AgentType
from .collection_routing import ConversationRoutingTrace
from .types import NonEmptyString

MessageRole = Literal["user", "assistant"]
VerificationStatus = Literal[
    "verified",
    "partial_verified",
    "not_required",
    "failed",
    "grounding_failed",
    "insufficient_evidence",
    "execution_limit_reached",
    "unavailable",
    "missing",
    "missing_evidence",
    "final_mismatch",
    "empty_response",
]


class AgentToolStep(BaseModel):
    call_id: str
    name: str
    arguments: str
    status: Literal["running", "success", "error"]
    result: str | None


class ConversationMessage(BaseModel):
    id: UUID | None
    conversation_id: UUID
    role: MessageRole
    content: NonEmptyString
    resources: DocumentRetrievedChunks = Field(default_factory=list)
    tool_activity: list[AgentToolStep] = Field(default_factory=list)
    created_at: datetime | None
    verification_status: VerificationStatus | None = None
    agent_type: AgentType | None = None


def citation_fragments(
    resources: DocumentRetrievedChunks,
) -> Iterator[DocumentRetrievedChunk]:
    """Expose each verified excerpt on the physical page where it appears."""
    seen_spans: set[tuple[UUID, UUID, int, int]] = set()
    for resource in resources:
        if not resource.source_spans:
            yield resource
            continue

        for span in resource.source_spans:
            key = (
                resource.document_id,
                span.page_id,
                span.start_offset,
                span.end_offset,
            )
            if key in seen_spans:
                continue
            seen_spans.add(key)
            yield resource.model_copy(
                update={
                    "page_id": span.page_id,
                    "page_number": span.page_number,
                    "text": span.text,
                    "source_spans": [],
                    "parent_id": None,
                }
            )


type ConversationMessages = list[ConversationMessage]


class Conversation(BaseModel):
    collection_id: UUID | None = None
    id: UUID
    created_at: datetime
    messages: ConversationMessages = Field(default_factory=list)
    routing: ConversationRoutingTrace | None = None


type Conversations = list[Conversation]


class ConversationHistoryItem(BaseModel):
    id: UUID
    collection_id: UUID | None
    created_at: datetime
    title: str | None
    preview: str


class ConversationHistoryPage(BaseModel):
    items: list[ConversationHistoryItem]
    next_cursor: str | None = None


class ClaimEvidence(BaseModel):
    claim: str
    chunk_ids: list[UUID] = Field(default_factory=list)
    page_ids: list[UUID] = Field(default_factory=list)


class ConversationMessageResponse(BaseModel):
    conversation_id: UUID
    user_message: ConversationMessage
    assistant_message: ConversationMessage
    # Ephemeral response mapping; it is not yet persisted with history.
    claim_evidence: list[ClaimEvidence] = Field(default_factory=list)
    verification_status: VerificationStatus = "not_required"
