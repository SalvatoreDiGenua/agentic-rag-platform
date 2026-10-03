from langchain.agents import create_agent
from ..models.agent_runtime import AgentRuntime
from ..services.retrieval import RetrievalService
from ..tools.search_knowledge_base import (
    SearchKnowledgeBaseContext,
    search_knowledge_base,
)
from ..dependencies.retrieval import get_retrieval_service
from fastapi import Depends
from .fake_agent import FakeAgent


def get_conversation_agent_runtime(
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
) -> AgentRuntime[SearchKnowledgeBaseContext]:
    agent = create_agent(
        model=FakeAgent(),
        tools=[search_knowledge_base],
        context_schema=SearchKnowledgeBaseContext,
    )
    context = SearchKnowledgeBaseContext(retrieval_service=retrieval_service)
    agent_runtime = AgentRuntime[SearchKnowledgeBaseContext](
        agent=agent, context=context
    )
    return agent_runtime
