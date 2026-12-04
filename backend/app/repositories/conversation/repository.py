from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from ...models.collection_routing import ConversationRoutingTrace
from ...models.conversation import (
    Conversation,
    ConversationHistoryItem,
    ConversationMessage,
    ConversationMessages,
    Conversations,
)


# Il servizio usa questo contratto per conservare messaggi, citazioni e traccia di
# instradamento.
class ConversationRepository(ABC):
    @abstractmethod
    def create(
        self,
        collection_id: UUID | None = None,
        *,
        routing: ConversationRoutingTrace | None = None,
    ) -> Conversation: ...

    @abstractmethod
    def get_all(self, collection_id: UUID | None = None) -> Conversations: ...

    @abstractmethod
    def list_history(
        self,
        collection_id: UUID | None,
        *,
        limit: int,
        before: tuple[datetime, UUID] | None = None,
    ) -> list[ConversationHistoryItem]: ...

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
