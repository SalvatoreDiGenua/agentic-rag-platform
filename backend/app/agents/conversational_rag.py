from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from ..dependencies.open_ai_model import get_open_ai_model
from ..models.agent_runtime import AgentRuntime
from ..services.retrieval import RetrievalService
from ..tools.search_knowledge_base import (
    SearchKnowledgeBaseContext,
    search_knowledge_base,
)
from ..dependencies.retrieval import get_retrieval_service
from fastapi import Depends


def get_conversation_agent_runtime(
    open_ai_model: ChatOpenAI = Depends(get_open_ai_model),
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
) -> AgentRuntime[SearchKnowledgeBaseContext]:
    agent = create_agent(
        model=open_ai_model,
        tools=[search_knowledge_base],
        context_schema=SearchKnowledgeBaseContext,
    )
    context = SearchKnowledgeBaseContext(retrieval_service=retrieval_service)
    agent_runtime = AgentRuntime[SearchKnowledgeBaseContext](
        agent=agent, context=context
    )
    return agent_runtime
