from uuid import UUID
from ..tools.search_knowledge_base import SearchKnowledgeBaseContext
from ..models.agent_runtime import AgentRuntime
from ..models.conversation import (
    Conversation,
    Conversations,
    ConversationMessage,
    MessageRole,
)
from ..models.document import DocumentRetrievedChunks
from ..repositories.conversation import ConversationRepository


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
        role: MessageRole,
        content: str,
        resources: DocumentRetrievedChunks | None = None,
    ) -> ConversationMessage:
        message = self.agent.invoke({"messages": [{"role": role, "content": content}]})
        print(message)
        return ConversationMessage(
            role=role,
            content=content,
            resources=resources or [],
        )
