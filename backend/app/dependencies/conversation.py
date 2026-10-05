from functools import lru_cache
from ..repositories.conversation import ConversationRepository
from ..repositories.in_memory_conversation import InMemoryConversationRepository
from ..services.conversation import ConversationService
from ..agents.conversational_rag import get_conversation_agent_runtime
from ..models.agent_runtime import AgentRuntime
from ..agents.tools.search_knowledge_base import SearchKnowledgeBaseContext
from fastapi import Depends


@lru_cache
def get_conversation_repository() -> ConversationRepository:
    return InMemoryConversationRepository()


def get_conversation_service(
    agent: AgentRuntime[SearchKnowledgeBaseContext] = Depends(
        get_conversation_agent_runtime
    ),
) -> ConversationService:
    return ConversationService(
        repository=get_conversation_repository(),
        agent=agent,
    )
