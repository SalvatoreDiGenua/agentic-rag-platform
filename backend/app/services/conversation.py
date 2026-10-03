from uuid import UUID

from ..models.agent_runtime import AgentRuntime
from ..models.conversation import (
    Conversation,
    Conversations,
    ConversationMessage,
    MessageRole,
)
from ..models.document import DocumentRetrievedChunks
from ..repositories.conversation import ConversationRepository
from ..tools.search_knowledge_base import SearchKnowledgeBaseContext
from langchain_core.messages import AIMessage, ToolMessage


class ConversationService:
    def __init__(
        self,
        repository: ConversationRepository,
        agent: AgentRuntime[SearchKnowledgeBaseContext],
    ):
        self.repository = repository
        self.agent = agent

    def create(self) -> Conversation:
        return self.repository.create()

    def get_all(self) -> Conversations:
        return self.repository.get_all()

    def get(self, conversation_id: UUID) -> Conversation | None:
        return self.repository.get(conversation_id)

    def add_message(
        self,
        conversation_id: UUID,
        role: MessageRole,
        content: str,
        resources: DocumentRetrievedChunks | None = None,
    ) -> ConversationMessage:
        message = ConversationMessage(
            role=role,
            content=content,
            resources=resources or [],
        )

        self.repository.add_message(conversation_id, message)

        return message

    def add_message_with_agent(
        self,
        conversation_id: UUID,
        content: str,
    ):
        user_message = self.add_message(
            conversation_id=conversation_id,
            role="user",
            content=content,
        )

        agent_result = self.agent.invoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": content,
                    }
                ]
            }
        )

        messages = agent_result["messages"]
        assistant_content = ""
        resources: DocumentRetrievedChunks = []

        for message in messages:
            if isinstance(message, ToolMessage):
                resources = message.artifact

            elif isinstance(message, AIMessage) and not message.tool_calls:
                assistant_content = message.content

        assistant_message = self.add_message(
            conversation_id=conversation_id,
            role="assistant",
            content=str(assistant_content),
            resources=resources,
        )

        return user_message, assistant_message
