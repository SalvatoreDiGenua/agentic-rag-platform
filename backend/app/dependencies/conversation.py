from functools import partial
from typing import Annotated

from fastapi import Depends
from loguru import logger
from sqlalchemy.orm import Session

from ..agents.context import KnowledgeBaseContext
from ..agents.langchaing_rag import get_langchain_conversation_agent
from ..agents.langgraph_rag import get_langgraph_conversation_agent
from ..config import Settings, get_settings
from ..models.agent_runtime import AgentRuntime
from ..models.agent_settings import AgentSettings, AgentType
from ..repositories.conversation.postgres import PostgresConversationRepository
from ..repositories.conversation.repository import ConversationRepository
from ..services.conversation import ConversationService
from ..services.document_clarification import request_document_clarification
from ..services.open_ai_model import build_open_ai_model
from ..services.query_understanding import QueryUnderstandingService
from ..services.retrieval import RetrievalService
from ..services.validation import ValidationService
from .agent_settings import get_current_agent_settings
from .database import get_session
from .query_understanding import get_query_understanding_service
from .retrieval import get_retrieval_service
from .validation import get_validation_service


def get_conversation_repository(
    session: Session = Depends(get_session),
) -> ConversationRepository:
    return PostgresConversationRepository(session=session)


def get_conversation_agent_runtime(
    agent_settings: Annotated[AgentSettings, Depends(get_current_agent_settings)],
    settings: Annotated[Settings, Depends(get_settings)],
    retrieval_service: Annotated[RetrievalService, Depends(get_retrieval_service)],
    validation_service: Annotated[ValidationService, Depends(get_validation_service)],
    planner: Annotated[
        QueryUnderstandingService | None, Depends(get_query_understanding_service)
    ] = None,
) -> AgentRuntime[KnowledgeBaseContext]:
    # La configurazione del turno seleziona il motore dell'agente e mantiene lo stesso
    # ambito per i suoi strumenti.
    agent_type = agent_settings.active_agent
    collection_id = retrieval_service.collection_id
    logger.info(
        "Conversation turn configuration agent={} retrieval_mode={} collection={}",
        agent_type.value,
        agent_settings.retrieval_mode.value,
        collection_id,
    )
    agent = (
        get_langgraph_conversation_agent()
        if agent_type == AgentType.LANGGRAPH
        else get_langchain_conversation_agent()
    )
    # Il contesto raccoglie i servizi riutilizzati dall'agente durante il recupero e la
    # verifica delle fonti.
    context = KnowledgeBaseContext(
        retrieval_service=retrieval_service,
        validation_service=validation_service,
        grounding_timeout_seconds=settings.grounding_timeout_seconds,
        retrieval_mode=agent_settings.retrieval_mode,
        collection_id=collection_id,
        query_understanding_enabled=settings.query_understanding_enabled,
        single_query_plan=settings.single_query_plan,
        retrieval_lexical=settings.retrieval_lexical,
        retrieval_rerank_after_fusion=settings.retrieval_rerank_after_fusion,
        planner=planner,
        agent_type=agent_type.value,
        turn_metrics_enabled=settings.agent_turn_metrics,
        tool_reuse_enabled=settings.agent_tool_reuse in ("both", agent_type.value),
    )
    return AgentRuntime(agent=agent, context=context, agent_type=agent_type)


def get_conversation_service(
    repository: ConversationRepository = Depends(get_conversation_repository),
    agent: AgentRuntime[KnowledgeBaseContext] = Depends(get_conversation_agent_runtime),
    settings: Settings = Depends(get_settings),
) -> ConversationService:
    return ConversationService(
        repository=repository,
        agent=agent,
        history_window=settings.agent_history_window,
        clarify=partial(
            request_document_clarification,
            lambda: build_open_ai_model(
                settings, timeout=8, max_retries=0, max_tokens=384
            ),
        ),
    )
