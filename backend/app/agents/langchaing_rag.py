# L'agente LangChain sceglie gli strumenti durante il turno, entro i limiti impostati
# dai middleware.

from functools import lru_cache

from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain_core.language_models import BaseChatModel

from ..services.open_ai_model import get_open_ai_model
from .context import KnowledgeBaseContext
from .middleware.answer_language import answer_language_reminder
from .middleware.grounding_guard import (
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
