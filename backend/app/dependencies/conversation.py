from ..dependencies.database import get_session
from ..repositories.conversation.postgres import PostgresConversationRepository
from ..repositories.conversation.repository import ConversationRepository
from ..services.conversation import ConversationService
from ..agents.conversational_rag import get_conversation_agent_runtime
from ..models.agent_runtime import AgentRuntime
from ..agents.tools.search_knowledge_base import SearchKnowledgeBaseContext
from fastapi import Depends
from sqlalchemy.orm import Session


def get_conversation_repository(
    session: Session = Depends(get_session),
) -> ConversationRepository:
    return PostgresConversationRepository(session=session)


def get_conversation_service(
    repository: ConversationRepository = Depends(get_conversation_repository),
    agent: AgentRuntime[SearchKnowledgeBaseContext] = Depends(
        get_conversation_agent_runtime
    ),
) -> ConversationService:
    return ConversationService(
        repository=repository,
        agent=agent,
    )
