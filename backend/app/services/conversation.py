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
from ..agents.middleware.grounding_guard import evaluate_final_answer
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

        try:
            agent_result = self.agent.invoke({"messages": messages})
        except Exception:
            logger.exception("Agent invocation failed for conversation {}", conversation_id)
            raise
        self._log_agent_steps(agent_result["messages"])
        assistant_content, resources = self._extract_agent_response(
            agent_result["messages"]
        )
        context = self.agent.context
        # A checked draft is safe to reuse if the model ran out of calls
        # immediately after a successful grounding check.
        no_final_answer = not str(assistant_content).strip()
        if no_final_answer and context.verification_status == "verified":
            assistant_content = context.verified_draft or ""
        if not str(assistant_content).strip():
            context.mark_verification_failed("empty_response")
            assistant_content = (
                "Non sono riuscito a completare una risposta verificabile. "
                "Prova con una domanda piu specifica."
            )
        if context.search_attempted or context.retrieved or context.pages_read:
            verdict = evaluate_final_answer(agent_result["messages"], str(assistant_content))
            if (
                verdict == "changed"
                and context.verification_status == "verified"
                and context.verified_draft
            ):
                # The last successful check protects this exact text, even
                # if the model later rewrote the final answer unsafely.
                assistant_content = context.verified_draft
                verdict = evaluate_final_answer(agent_result["messages"], assistant_content)
            recovered_draft = (
                no_final_answer
                and context.verification_status == "verified"
                and context.verified_draft == assistant_content
                and verdict == "missing"
            )
            if (verdict != "ok" and not recovered_draft) or (
                context.verified_draft != assistant_content
            ):
                logger.warning(
                    "Rejected unverified answer for conversation {}: {}",
                    conversation_id, verdict,
                )
                if context.verification_status == "verified":
                    context.mark_verification_failed("final_mismatch")
                elif context.verification_status == "not_required":
                    context.mark_verification_failed("missing")
                assistant_content = (
                    "Non posso fornire una risposta verificata sulla base dei "
                    "documenti disponibili. Riformula la domanda o riprova."
                )
                resources = []
            else:
                # These are the actual chunks presented for verification;
                # page reads are not persisted as synthetic chunk IDs.
                resources = context.verified_retrieved_chunks()
        else:
            # No knowledge-base search: greeting, small talk, or isolated
            # scripted tests using artifacts directly.
            resources = [
                resource for resource in resources
                if resource.chunk_id not in context.rejected_chunk_ids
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
