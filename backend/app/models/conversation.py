from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field
from ..models.document import DocumentRetrievedChunks
from .types import NonEmptyString

MessageRole = Literal["user", "assistant"]


class ConversationMessage(BaseModel):
    id: UUID | None
    conversation_id: UUID
    role: MessageRole
    content: NonEmptyString
    resources: DocumentRetrievedChunks = Field(default_factory=list)
    created_at: datetime | None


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


class ConversationMessageResponse(BaseModel):
    conversation_id: UUID
    user_message: ConversationMessage
    assistant_message: ConversationMessage
    verification_status: Literal["verified", "partial_verified", "not_required", "failed", "grounding_failed", "insufficient_evidence", "execution_limit_reached", "unavailable", "missing", "missing_evidence", "final_mismatch", "empty_response"] = "not_required"
