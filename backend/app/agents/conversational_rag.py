from typing import Any
from langchain.agents import create_agent,
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from ..models.agent_runtime import AgentRuntime
from ..services.retrieval import RetrievalService
from ..tools.search_knowledge_base import SearchKnowledgeBaseContext, search_knowledge_base
from ..dependencies.retrieval import  get_retrieval_service
from fastapi import Depends

class FakeAgentModel(FakeMessagesListChatModel):
    def __init__(self):
        super().__init__(responses=[])

    def bind_tools(
        self,
        tools: Any,
        *,
        tool_choice: str | dict | None = None,
        **kwargs: Any,
    ) -> "FakeAgentModel":
        return self

    def invoke(self, input, config=None, **kwargs):
        messages = input if isinstance(input, list) else input["messages"]

        has_tool_result = any(message.type == "tool" for message in messages)

        if not has_tool_result:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_knowledge_base",
                        "args": {
                            "query": "test first invoke",
                        },
                        "id": "test-call-1",
                        "type": "tool_call",
                    }
                ],
            )

        return AIMessage(
            content="Tool eseguito correttamente.",
        )


fake_model = FakeAgentModel()


def get_conversation_agent_runtime(retrieval_service:RetrievalService = Depends(get_retrieval_service)) -> AgentRuntime[SearchKnowledgeBaseContext]:
    agent = create_agent(
                model=fake_model,
                tools=[search_knowledge_base],
                context_schema=SearchKnowledgeBaseContext,
            )
    context = SearchKnowledgeBaseContext(retrieval_service=retrieval_service)
    agent_runtime = AgentRuntime[SearchKnowledgeBaseContext](
        agent = agent,
        context=context
    )
    return agent_runtime
