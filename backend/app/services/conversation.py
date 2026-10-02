from uuid import UUID

from ..models.conversation import Conversation, ConversationMessage
from ..repositories.conversation import ConversationRepository


class ConversationService:
    def __init__(self, repository: ConversationRepository):
        self.repository = repository

    def create(self) -> Conversation:
        return self.repository.create()

    def get(self, conversation_id: UUID) -> Conversation | None:
        return self.repository.get(conversation_id)

    def add_message(
        self,
        conversation_id: UUID,
        role: str,
        content: str,
    ) -> ConversationMessage:
        message = ConversationMessage(role=role, content=content)
        self.repository.add_message(conversation_id, message)
        return message
