from uuid import UUID

from ..models.conversation import Conversation, ConversationMessage
from .conversation import ConversationRepository


class InMemoryConversationRepository(ConversationRepository):
    def __init__(self):
        self._conversations: dict[UUID, Conversation] = {}

    def create(self) -> Conversation:
        conversation = Conversation()
        self._conversations[conversation.id] = conversation
        return conversation

    def get(self, conversation_id: UUID) -> Conversation | None:
        return self._conversations.get(conversation_id)

    def add_message(
        self, conversation_id: UUID, message: ConversationMessage
    ) -> Conversation:
        conversation = self._conversations[conversation_id]
        conversation.messages.append(message)
        return conversation
