from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4
from pydantic import BaseModel, Field
from ..models.document import DocumentRetrievedChunks
from .types import NonEmptyString

MessageRole = Literal["user", "assistant"]


class Conversation(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    messages: ConversationMessages = Field(default_factory=list)


type Conversations = list[Conversation]


class ConversationMessage(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    conversation_id: UUID
    role: MessageRole
    content: NonEmptyString
    resources: DocumentRetrievedChunks = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


type ConversationMessages = list[ConversationMessage]


class CreateMessageRequest(BaseModel):
    query: NonEmptyString


class ConversationMessageResponse(BaseModel):
    conversation_id: UUID
    user_message: ConversationMessage
    assistant_message: ConversationMessage
