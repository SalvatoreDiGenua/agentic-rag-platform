from uuid import UUID
from ..models.agent_runtime import AgentRuntime
from ..models.conversation import (
    Conversation,
    Conversations,
    ConversationMessage,
    ConversationMessages,
    MessageRole,
)
from ..models.document import DocumentRetrievedChunk, DocumentRetrievedChunks
from ..repositories.conversation.repository import ConversationRepository
from ..agents.tools.search_knowledge_base import SearchKnowledgeBaseContext
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage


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
        _resources = (
            [resource for resource in resources]
            if resources is not None and len(resources) > 0
            else []
        )
        conversation_message = ConversationMessage(
            id=None,
            conversation_id=conversation_id,
            content=content,
            role=role,
            resources=_resources,
            created_at=None,
        )
        return self.repository.add_message(
            conversation_id=conversation_id, message=conversation_message
        )

    def add_message_with_agent(
        self,
        conversation_id: UUID,
        content: str,
    ) -> tuple[ConversationMessage, ConversationMessage]:
        user_message = self.add_message(
            conversation_id=conversation_id,
            role="user",
            content=content,
        )

        conversation_messages = self.repository.get_messages(
            conversation_id=conversation_id
        )
        messages = self._map_messages_to_langchain(conversation_messages)

        agent_result = self.agent.invoke({"messages": messages})
        assistant_content, resources = self._extract_agent_response(
            agent_result["messages"]
        )

        assistant_message = self.add_message(
            conversation_id=conversation_id,
            role="assistant",
            content=str(assistant_content),
            resources=resources,
        )

        return user_message, assistant_message

    def delete(self, conversation_id: UUID) -> bool:
        return self.repository.delete(conversation_id=conversation_id)

    def exsist(self, conversation_id: UUID) -> bool:
        return self.repository.exists(conversation_id=conversation_id)

    def _extract_agent_response(
        self,
        messages: list[AIMessage | ToolMessage],
    ) -> tuple[str, DocumentRetrievedChunks]:
        assistant_content = ""
        resources_map: dict[
            tuple[UUID, UUID, UUID],
            DocumentRetrievedChunk,
        ] = {}

        for message in messages:
            if isinstance(message, ToolMessage):
                for resource in message.artifact or []:
                    resource_key = (
                        resource.document_id,
                        resource.page_id,
                        resource.chunk_id,
                    )

                    current_resource = resources_map.get(resource_key)

                    if (
                        current_resource is None
                        or resource.score > current_resource.score
                    ):
                        resources_map[resource_key] = resource

            elif isinstance(message, AIMessage) and not message.tool_calls:
                assistant_content = message.content

        return assistant_content, list(resources_map.values())

    def _map_messages_to_langchain(
        self, messages: ConversationMessages
    ) -> list[AIMessage | HumanMessage]:
        return [
            (
                AIMessage(content=message.content)
                if message.role == "assistant"
                else HumanMessage(content=message.content)
            )
            for message in messages
        ]
