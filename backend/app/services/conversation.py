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
from ..agents.context import KnowledgeBaseContext
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from loguru import logger


class ConversationService:
    def __init__(
        self,
        repository: ConversationRepository,
        agent: AgentRuntime[KnowledgeBaseContext],
        history_window: int = 12,
    ):
        self.repository = repository
        self.agent = agent
        self.history_window = history_window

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
        self._log_agent_steps(agent_result["messages"])
        assistant_content, resources = self._extract_agent_response(
            agent_result["messages"]
        )
        # Se il giudice (grade_retrieved_chunks) ha scartato dei chunk, non
        # vanno mostrati come fonti della risposta.
        rejected_ids = self.agent.context.rejected_chunk_ids
        resources = [
            resource for resource in resources if resource.chunk_id not in rejected_ids
        ]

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
        # Finestra scorrevole: all'agent si passano solo gli ultimi N messaggi,
        # altrimenti i token (e i costi) crescono a ogni turno.
        window = list(messages)[-self.history_window :]
        # Il primo messaggio deve essere dell'utente: se la finestra inizia con
        # una risposta dell'assistente, la si scarta.
        while window and window[0].role == "assistant":
            window.pop(0)

        return [
            (
                AIMessage(content=message.content)
                if message.role == "assistant"
                else HumanMessage(content=message.content)
            )
            for message in window
        ]

    def _log_agent_steps(self, messages: list) -> None:
        """Registra la sequenza di tool chiamati dall'agent: utile per vedere
        se ha davvero seguito il flusso cerca -> valuta -> verifica."""
        steps = [
            tool_call["name"]
            for message in messages
            if isinstance(message, AIMessage)
            for tool_call in message.tool_calls
        ]
        logger.info("Agent conversation, tool chiamati: {}", steps or "nessuno")
