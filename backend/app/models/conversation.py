from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field
from ..models.document import DocumentRetrievedChunks
from .agent_settings import AgentType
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


type ConversationMessages = list[ConversationMessage]


class Conversation(BaseModel):
    id: UUID
    created_at: datetime
    messages: ConversationMessages = Field(default_factory=list)


type Conversations = list[Conversation]


class ConversationMessageChunks(BaseModel):
    message_id: UUID
    chunk_id: UUID
    score: float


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
