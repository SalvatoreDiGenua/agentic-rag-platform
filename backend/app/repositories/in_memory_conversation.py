from uuid import UUID

from ..models.conversation import Conversation, Conversations, ConversationMessage
from .conversation import ConversationRepository


class InMemoryConversationRepository(ConversationRepository):
    def __init__(self):
        self._conversations: dict[UUID, Conversation] = {}

    def get_all(self) -> Conversations:
        conversations: Conversations = [
            self._conversations[key] for key in self._conversations
        ]
        return conversations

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

    def delete(self, conversation_id: UUID) -> bool:
        self._conversations.pop(conversation_id)
        return True
