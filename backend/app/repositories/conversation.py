from abc import ABC, abstractmethod
from uuid import UUID
from ..models.conversation import Conversation, Conversations, ConversationMessage


class ConversationRepository(ABC):
    @abstractmethod
    def create(self) -> Conversation: ...

    @abstractmethod
    def get_all(self) -> Conversations: ...

    @abstractmethod
    def get(self, conversation_id: UUID) -> Conversation | None: ...

    @abstractmethod
    def add_message(
        self, conversation_id: UUID, message: ConversationMessage
    ) -> ConversationMessage: ...

    @abstractmethod
    def delete(self, conversation_id: UUID) -> bool: ...
