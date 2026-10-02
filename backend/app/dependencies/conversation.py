from functools import lru_cache
from ..repositories.conversation import ConversationRepository
from ..repositories.in_memory_conversation import InMemoryConversationRepository
from ..services.conversation import ConversationService
from ..agents.conversational_rag import get_conversation_agent_runtime


@lru_cache
def get_conversation_repository() -> ConversationRepository:
    return InMemoryConversationRepository()


def get_conversation_service() -> ConversationService:
    return ConversationService(
        repository=get_conversation_repository(), agent=get_conversation_agent_runtime()
    )
