from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from ..models.document import DocumentRetrievedChunks

MessageRole = Literal["user", "assistant"]


class ConversationMessage(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    role: MessageRole
    content: str
    resources: DocumentRetrievedChunks = Field(default_factory=list)  # type: ignore
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


type ConversationMessages = list[ConversationMessage]


class Conversation(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    messages: ConversationMessages = Field(default_factory=list)  # type: ignore


type Conversations = list[Conversation]


class CreateMessageRequest(BaseModel):
    content: str = Field(min_length=1)


class ConversationMessageResponse(BaseModel):
    conversation_id: UUID
    user_message: ConversationMessage
    assistant_message: ConversationMessage
