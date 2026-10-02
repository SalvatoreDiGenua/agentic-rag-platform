from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


MessageRole = Literal["user", "assistant"]


class ConversationMessage(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    role: MessageRole
    content: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Conversation(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    messages: list[ConversationMessage] = Field(default_factory=list)


class CreateMessageRequest(BaseModel):
    content: str = Field(min_length=1)


class ConversationMessageResponse(BaseModel):
    conversation_id: UUID
    user_message: ConversationMessage
    assistant_message: ConversationMessage
