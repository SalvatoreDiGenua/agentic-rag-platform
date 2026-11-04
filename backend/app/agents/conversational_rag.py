from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain_core.language_models import BaseChatModel

from ..config import Settings
from ..dependencies.config import get_settings
from ..dependencies.open_ai_model import get_open_ai_model
from ..dependencies.retrieval import get_retrieval_service
from ..dependencies.validation import get_validation_service
from ..models.agent_runtime import AgentRuntime
from ..services.retrieval import RetrievalService
from ..services.validation import ValidationService
from .context import KnowledgeBaseContext
from .middleware.answer_language import answer_language_reminder
from .middleware.grounding_guard import (
    MAX_MODEL_CALLS_PER_RUN,
    grounding_guard,
    GroundingFinalizer,
)
from .prompts import CONVERSATION_SYSTEM_PROMPT
from .tools.check_answer_grounding import check_answer_grounding
from .tools.grade_retrieved_chunks import grade_retrieved_chunks
from .tools.list_documents import list_documents
from .tools.read_page import read_page
from .tools.search_knowledge_base import search_knowledge_base

TOOL_RUN_LIMITS = {
    "search_knowledge_base": 3,
    "grade_retrieved_chunks": 4,
    "read_page": 3,
    "list_documents": 1,
}


def build_conversation_agent(model: BaseChatModel):
    """Costruisce (e compila) l'agent. Non dipende dalla richiesta corrente:
    i servizi con stato per richiesta arrivano a runtime tramite il `context`."""
    return create_agent(
        model=model,
        tools=[
            list_documents,
            search_knowledge_base,
            grade_retrieved_chunks,
            read_page,
            check_answer_grounding,
        ],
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
def get_conversation_agent():
    """L'agent compilato è uguale per tutte le richieste: si costruisce una volta."""
    return build_conversation_agent(get_open_ai_model())


def get_conversation_agent_runtime(
    settings: Annotated[Settings, Depends(get_settings)],
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
    validation_service: ValidationService = Depends(get_validation_service),
) -> AgentRuntime[KnowledgeBaseContext]:
    # Per richiesta cambia solo il contesto (sessione DB, registro dei chunk).
    context = KnowledgeBaseContext(
        retrieval_service=retrieval_service,
        validation_service=validation_service,
        grounding_timeout_seconds=settings.grounding_timeout_seconds,
    )
    return AgentRuntime[KnowledgeBaseContext](
        agent=get_conversation_agent(), context=context
    )
