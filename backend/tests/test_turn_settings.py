# Ogni messaggio deve leggere la configurazione aggiornata e avere un contesto proprio,
# sia per la risposta singola sia per lo streaming.

"""Administration changes must reach the next turn, including existing chats."""

import json
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.api import conversations
from app.config import Settings, get_settings
from app.dependencies.conversation import get_conversation_repository
from app.dependencies.database import get_session
from app.dependencies.document import get_document_service
from app.dependencies.retrieval import get_retrieval_service
from app.dependencies.validation import get_validation_service
from app.models.agent_settings import AgentType
from app.models.retrieval import RetrievalMode
from tests.helpers import FakeConversationRepository


@pytest.mark.parametrize("streaming", [False, True])
def test_each_message_reads_both_settings_and_builds_an_isolated_context(streaming):
    selected = {"active_agent": "langchain", "retrieval_mode": "vector"}
    reads, invocations = [], []

    def execute(statement):
        reads.append(dict(selected))
        return SimpleNamespace(
            mappings=lambda: SimpleNamespace(one_or_none=lambda: dict(selected))
        )

    class CompiledAgent:
        def __init__(self, agent_type):
            self.agent_type = agent_type

        def invoke(self, payload, config=None, *, context, **kwargs):
            assert reads[-1] == {
                "active_agent": self.agent_type.value,
                "retrieval_mode": context.retrieval_mode.value,
            }
            invocations.append(context)
            return {
                "messages": [
                    AIMessage(
                        content=f"{self.agent_type.value}:{context.retrieval_mode.value}"
                    )
                ]
            }

        def stream(self, payload, config=None, *, context, **kwargs):
            value = self.invoke(payload, config, context=context)
            yield ("values", value) if self.agent_type == AgentType.LANGGRAPH else value

    repository = FakeConversationRepository()
    repository.exists = lambda **kwargs: True

    class Documents:
        async def to_domain_document(self, file):
            return None

    scope = uuid4()
    api = FastAPI()
    api.include_router(conversations.router, prefix="/conversations")
    api.dependency_overrides[get_session] = lambda: SimpleNamespace(execute=execute)
    api.dependency_overrides[get_conversation_repository] = lambda: repository
    api.dependency_overrides[get_document_service] = Documents
    api.dependency_overrides[get_retrieval_service] = lambda: SimpleNamespace(
        collection_id=scope
    )
    api.dependency_overrides[get_validation_service] = lambda: Mock()
    api.dependency_overrides[get_settings] = lambda: Settings.model_construct()
    path = f"/conversations/{uuid4()}/messages"
    with (
        patch(
            "app.dependencies.conversation.get_langchain_conversation_agent",
            return_value=CompiledAgent(AgentType.LANGCHAIN),
        ),
        patch(
            "app.dependencies.conversation.get_langgraph_conversation_agent",
            return_value=CompiledAgent(AgentType.LANGGRAPH),
        ),
        TestClient(api) as client,
    ):
        for agent in AgentType:
            for mode in RetrievalMode:
                selected.update(active_agent=agent.value, retrieval_mode=mode.value)
                before = len(reads)
                response = (
                    client.post(path + "/stream", json={"query": "Domanda"})
                    if streaming
                    else client.post(path, data={"query": "Domanda"})
                )
                assert response.status_code == 200, response.text
                assert len(reads) == before + 1
                if streaming:
                    events = [json.loads(line) for line in response.text.splitlines()]
                    assert not any(event["type"] == "error" for event in events)
                    assert (
                        next(event for event in events if event["type"] == "done")[
                            "agent_type"
                        ]
                        == agent.value
                    )
                    assert (
                        next(event for event in events if event["type"] == "content")[
                            "delta"
                        ]
                        == f"{agent.value}:{mode.value}"
                    )
                else:
                    assert (
                        response.json()["assistant_message"]["agent_type"]
                        == agent.value
                    )
                    assert (
                        response.json()["assistant_message"]["content"]
                        == f"{agent.value}:{mode.value}"
                    )
    assert len(invocations) == 6
    assert len({id(context) for context in invocations}) == 6
    assert all(context.collection_id == scope for context in invocations)
