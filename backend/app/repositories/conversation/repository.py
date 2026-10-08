from abc import ABC, abstractmethod
from uuid import UUID
from ...models.conversation import (
    Conversation,
    ConversationMessages,
    Conversations,
    ConversationMessage,
)


class ConversationRepository(ABC):
    @abstractmethod
    def create(self) -> Conversation: ...

    @abstractmethod
    def get_all(self) -> Conversations: ...

    @abstractmethod
    def get(self, conversation_id: UUID) -> Conversation | None: ...

    @abstractmethod
    def delete(self, conversation_id: UUID) -> bool: ...

    @abstractmethod
    def exists(self, conversation_id: UUID) -> bool: ...

    @abstractmethod
    def add_message(
        self, conversation_id: UUID, message: ConversationMessage
    ) -> ConversationMessage: ...

    @abstractmethod
    def get_messages(self, conversation_id: UUID) -> ConversationMessages: ...
