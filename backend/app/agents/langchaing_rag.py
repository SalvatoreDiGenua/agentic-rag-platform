from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain_core.language_models import BaseChatModel
from loguru import logger

from ..config import Settings
from ..dependencies.agent_settings import get_current_agent_settings
from ..dependencies.config import get_settings
from ..dependencies.open_ai_model import get_open_ai_model
from ..dependencies.query_understanding import get_query_understanding_service
from ..dependencies.retrieval import get_retrieval_service
from ..dependencies.validation import get_validation_service
from ..models.agent_runtime import AgentRuntime
from ..models.agent_settings import AgentSettings, AgentType
from ..services.query_understanding import QueryUnderstandingService
from ..services.retrieval import RetrievalService
from ..services.validation import ValidationService
from .context import KnowledgeBaseContext
from .langgraph_rag import get_langgraph_conversation_agent
from .middleware.answer_language import answer_language_reminder
from .middleware.grounding_guard import (
    MAX_MODEL_CALLS_PER_RUN,  # noqa: F401
    GroundingFinalizer,
    grounding_guard,
)
from .prompts import CONVERSATION_SYSTEM_PROMPT
from .rag_tools import CONVERSATION_TOOLS, TOOL_RUN_LIMITS


def build_langchain_conversation_agent(model: BaseChatModel):
    """Costruisce (e compila) l'agent. Non dipende dalla richiesta corrente:
    i servizi con stato per richiesta arrivano a runtime tramite il `context`."""
    return create_agent(
        model=model,
        tools=CONVERSATION_TOOLS,
        middleware=[
            answer_language_reminder,
            GroundingFinalizer(model),
            grounding_guard,
            *[
                ToolCallLimitMiddleware(
                    tool_name=tool_name, run_limit=limit, exit_behavior="continue"
                )
                for tool_name, limit in TOOL_RUN_LIMITS.items()
            ],
        ],
        context_schema=KnowledgeBaseContext,
        system_prompt=CONVERSATION_SYSTEM_PROMPT,
    ).with_config({"recursion_limit": 100})


@lru_cache
def get_langchain_conversation_agent():
    """L'agent compilato è uguale per tutte le richieste: si costruisce una volta."""
    return build_langchain_conversation_agent(get_open_ai_model())


def get_conversation_agent_runtime(
    agent_settings: Annotated[AgentSettings, Depends(get_current_agent_settings)],
    settings: Annotated[Settings, Depends(get_settings)],
    retrieval_service: Annotated[RetrievalService, Depends(get_retrieval_service)],
    validation_service: Annotated[ValidationService, Depends(get_validation_service)],
    planner: Annotated[
        QueryUnderstandingService | None, Depends(get_query_understanding_service)
    ] = None,
) -> AgentRuntime[KnowledgeBaseContext]:
    logger.info(
        "Conversation turn configuration agent={} retrieval_mode={} collection={}",
        agent_settings.active_agent.value,
        agent_settings.retrieval_mode.value,
        retrieval_service.collection_id,
    )
    agent_type = agent_settings.active_agent
    agent = (
        get_langgraph_conversation_agent()
        if agent_type == AgentType.LANGGRAPH
        else get_langchain_conversation_agent()
    )
    context = KnowledgeBaseContext(
        retrieval_service=retrieval_service,
        validation_service=validation_service,
        grounding_timeout_seconds=settings.grounding_timeout_seconds,
        retrieval_mode=agent_settings.retrieval_mode,
        collection_id=retrieval_service.collection_id,
        query_understanding_enabled=getattr(
            settings, "query_understanding_enabled", False
        ),
        single_query_plan=getattr(settings, "single_query_plan", False),
        retrieval_lexical=getattr(settings, "retrieval_lexical", False),
        retrieval_rerank_after_fusion=getattr(
            settings, "retrieval_rerank_after_fusion", False
        ),
        planner=planner,
        agent_type=agent_type.value,
    )
    return AgentRuntime[KnowledgeBaseContext](
        agent=agent, context=context, agent_type=agent_type
    )
