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
        _resources = list(resources) if resources else []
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

        try:
            agent_result = self.agent.invoke({"messages": messages})
        except Exception:
            logger.exception("Agent invocation failed for conversation {}", conversation_id)
            raise
        self._log_agent_steps(agent_result["messages"])
        assistant_content, resources = self._resolve_agent_response(
            conversation_id, agent_result["messages"]
        )

        assistant_message = self.add_message(
            conversation_id=conversation_id,
            role="assistant",
            content=str(assistant_content),
            resources=resources,
        )

        return user_message, assistant_message

    def _resolve_agent_response(
        self, conversation_id: UUID, messages: list[AIMessage | ToolMessage]
    ) -> tuple[str, DocumentRetrievedChunks]:
        """Applica il grounding prima di persistere la risposta dell'assistente.

        Tiene separate le regole di verifica dalla gestione della conversazione.
        """
        assistant_content, resources = self._extract_agent_response(
            messages
        )
        context = self.agent.context
        if context.search_attempted or context.retrieved or context.pages_read:
            if context.has_verified_answer and context.verified_draft:
                # La bozza verificata va salvata senza modifiche: un testo diverso
                # non sarebbe più coperto dallo stesso controllo delle fonti.
                assistant_content = context.verified_draft
                resources = context.verified_retrieved_chunks()
            else:
                resources = []
                limit_hit = any(
                    (
                        isinstance(message, ToolMessage)
                        and str(message.content).startswith("Tool call limit exceeded")
                    ) or (
                        isinstance(message, AIMessage)
                        and str(message.content).startswith("Model call limit exceeded")
                    )
                    for message in agent_result["messages"]
                )
                if limit_hit and context.verification_status in (
                    "not_required", "missing", "missing_evidence"
                ):
                    context.mark_verification_failed("execution_limit_reached")
                if context.verification_status in ("not_required", "missing", "missing_evidence"):
                    usable, _ = context.resolve(None)
                    context.verification_status = (
                        "insufficient_evidence" if not usable else "missing"
                    )
                elif context.verification_status in ("failed",):
                    context.verification_status = "grounding_failed"
                if context.verification_status == "insufficient_evidence":
                    assistant_content = (
                        "Non ho trovato informazioni documentali sufficienti per "
                        "rispondere. Prova una ricerca più specifica."
                    )
                elif context.verification_status == "execution_limit_reached":
                    assistant_content = (
                        "Non sono riuscito a completare la verifica entro "
                        "il limite di esecuzione. Riprova più tardi."
                    )
                else:
                    assistant_content = (
                        "Non posso fornire una risposta verificata sulla base dei "
                        "documenti disponibili. Riformula la domanda o riprova."
                    )
                logger.warning(
                    "Rejected document answer for conversation {} (status={}, checks={}, searches={})",
                    conversation_id,
                    context.verification_status,
                    context.grounding_checks,
                    context.search_count,
                )
        else:
            resources = [
                resource for resource in resources
                if resource.chunk_id not in context.rejected_chunk_ids
            ]
            if not str(assistant_content).strip():
                context.mark_verification_failed("empty_response")
                assistant_content = "Non sono riuscito a completare una risposta. Riprova."

        return str(assistant_content), resources

    def delete(self, conversation_id: UUID) -> bool:
        return self.repository.delete(conversation_id=conversation_id)

    def exists(self, conversation_id: UUID) -> bool:
        return self.repository.exists(conversation_id=conversation_id)

    def exsist(self, conversation_id: UUID) -> bool:
        """Deprecated spelling, kept for compatibility with older callers."""
        return self.exists(conversation_id)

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
