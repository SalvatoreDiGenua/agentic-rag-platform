# Il servizio carica la cronologia necessaria all'agente e salva la risposta del turno
# con fonti ed eventi degli strumenti.

from collections.abc import Generator
from contextlib import closing
from datetime import UTC, datetime
from uuid import UUID

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from loguru import logger

from ..agents.context import KnowledgeBaseContext
from ..agents.partial_response import best_effort_document_response
from ..agents.tool_activity import collect_tool_updates
from ..models.agent_runtime import AgentRuntime
from ..models.agent_settings import AgentType
from ..models.conversation import (
    AgentToolStep,
    ConversationMessage,
    ConversationMessages,
    MessageRole,
    VerificationStatus,
)
from ..models.document import DocumentRetrievedChunk, DocumentRetrievedChunks
from ..repositories.conversation.repository import ConversationRepository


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
        self.stream_token_usage: dict = {}

    def add_message(
        self,
        conversation_id: UUID,
        role: MessageRole,
        content: str,
        resources: DocumentRetrievedChunks | None = None,
        tool_activity: list[AgentToolStep] | None = None,
        verification_status: VerificationStatus | None = None,
        agent_type: AgentType | None = None,
    ) -> ConversationMessage:
        _resources = list(resources) if resources else []
        conversation_message = ConversationMessage(
            id=None,
            conversation_id=conversation_id,
            content=content,
            role=role,
            resources=_resources,
            tool_activity=tool_activity or [],
            created_at=datetime.now(UTC) if role == "assistant" else None,
            verification_status=verification_status,
            agent_type=agent_type,
        )
        return self.repository.add_message(
            conversation_id=conversation_id, message=conversation_message
        )

    def add_message_with_agent(
        self,
        conversation_id: UUID,
        content: str,
    ) -> tuple[ConversationMessage, ConversationMessage]:
        user_message, messages = self._start_turn(conversation_id, content)
        try:
            result = self.agent.invoke({"messages": messages})
        except Exception:
            logger.exception(
                "Agent invocation failed for conversation {}", conversation_id
            )
            raise
        messages = result["messages"]
        activity = result.get("tool_activity")
        if activity is None:
            steps: dict[str, AgentToolStep] = {}
            for _ in collect_tool_updates(messages, steps):
                pass
            activity = list(steps.values())
        return user_message, self._save_agent_response(
            conversation_id, messages, activity
        )

    def stream_message_with_agent(
        self,
        conversation_id: UUID,
        content: str,
    ) -> Generator[AgentToolStep | tuple[ConversationMessage, ConversationMessage]]:
        user_message, messages = self._start_turn(conversation_id, content)
        steps: dict[str, AgentToolStep] = {}
        # LangGraph emette eventi propri, mentre LangChain li rende disponibili nei
        # messaggi.
        native_activity = self.agent.agent_type == AgentType.LANGGRAPH
        stream_mode = ["values", "custom"] if native_activity else "values"
        usage = UsageMetadataCallbackHandler()
        with closing(
            self.agent.stream(
                {"messages": messages},
                config={"callbacks": [usage]},
                stream_mode=stream_mode,
            )
        ) as stream:
            for update in stream:
                if not native_activity:
                    messages = update["messages"]
                    yield from collect_tool_updates(messages, steps)
                    continue
                mode, data = update
                if mode == "values":
                    messages = data["messages"]
                elif isinstance(data, AgentToolStep):
                    steps[data.call_id] = data
                    yield data
        self.stream_token_usage = usage.usage_metadata
        assistant = self._save_agent_response(
            conversation_id, messages, list(steps.values())
        )
        yield user_message, assistant

    def _start_turn(
        self,
        conversation_id: UUID,
        content: str,
    ) -> tuple[ConversationMessage, list[BaseMessage]]:
        user_message = self.add_message(
            conversation_id=conversation_id,
            role="user",
            content=content,
        )

        conversation_messages = self.repository.get_messages(
            conversation_id=conversation_id
        )
        # A concurrent request can commit between our insert and this read.
        current_index = next(
            (
                index
                for index, message in enumerate(conversation_messages)
                if user_message.id is not None and message.id == user_message.id
            ),
            None,
        )
        if current_index is not None:
            history = conversation_messages[:current_index]
        else:
            history = [
                message
                for message in conversation_messages
                if user_message.created_at is not None
                and message.created_at is not None
                and message.created_at < user_message.created_at
            ]
        messages = self._map_messages_to_langchain([*history, user_message])
        context = self.agent.context
        context.conversation_id = conversation_id
        context.original_question = content
        context.prior_messages = messages[:-1][-4:]
        return user_message, messages

    def _save_agent_response(
        self,
        conversation_id: UUID,
        messages: list[BaseMessage],
        steps: list[AgentToolStep],
    ) -> ConversationMessage:
        logger.info(
            "Agent conversation, tool chiamati: {}",
            [step.name for step in steps] or "nessuno",
        )
        assistant_content, resources = self._resolve_agent_response(
            conversation_id, messages
        )
        context = self.agent.context
        if context.single_query_plan and context.query_understanding_enabled:
            logger.bind(
                conversation=str(conversation_id),
                agent=context.agent_type,
                routing_calls=context.routing_calls,
                routing_ms=context.routing_duration_ms,
                planner_calls=context.planner_call_count,
                planner_ms=context.planner_duration_ms,
                grading_calls=context.grading_calls,
                grading_ms=context.grading_duration_ms,
                grounding_calls=context.grounding_checks,
                retrieval_attempts=context.search_count,
            ).info("conversation_phase_metrics")
        return self.add_message(
            conversation_id=conversation_id,
            role="assistant",
            content=str(assistant_content),
            resources=resources,
            tool_activity=steps,
            verification_status=self.agent.context.verification_status,
            agent_type=self.agent.agent_type,
        )

    def _resolve_agent_response(
        self, conversation_id: UUID, messages: list[BaseMessage]
    ) -> tuple[str, DocumentRetrievedChunks]:
        """Applica il grounding prima di persistere la risposta dell'assistente.

        Tiene separate le regole di verifica dalla gestione della conversazione.
        """
        assistant_content, resources = self._extract_agent_response(messages)
        context = self.agent.context
        if (
            context.policy_stop_reason == "ambiguous"
            and not context.resolve_evidence(None)[0]
        ):
            context.verification_status = "not_required"
            return best_effort_document_response(context), []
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
                    )
                    or (
                        isinstance(message, AIMessage)
                        and str(message.content).startswith("Model call limit exceeded")
                    )
                    for message in messages
                )
                if limit_hit and context.verification_status in (
                    "not_required",
                    "missing",
                    "missing_evidence",
                ):
                    context.mark_verification_failed("execution_limit_reached")
                if context.verification_status in (
                    "not_required",
                    "missing",
                    "missing_evidence",
                ):
                    usable, _ = context.resolve_evidence(None)
                    context.verification_status = (
                        "insufficient_evidence" if not usable else "missing"
                    )
                elif context.verification_status in ("failed",):
                    context.verification_status = "grounding_failed"
                assistant_content = best_effort_document_response(
                    context, assistant_content
                )
                logger.warning(
                    "Document answer without positive grounding for conversation {} (status={}, checks={}, searches={})",
                    conversation_id,
                    context.verification_status,
                    context.grounding_checks,
                    context.search_count,
                )
        else:
            resources = [
                resource
                for resource in resources
                if resource.chunk_id not in context.rejected_chunk_ids
            ]
            if not str(assistant_content).strip():
                context.mark_verification_failed("empty_response")
                assistant_content = (
                    "Non sono riuscito a completare una risposta. Riprova."
                )

        return str(assistant_content), resources

    def exists(self, conversation_id: UUID) -> bool:
        return self.repository.exists(conversation_id=conversation_id)

    def _extract_agent_response(
        self,
        messages: list[BaseMessage],
    ) -> tuple[str, DocumentRetrievedChunks]:
        assistant_content = ""
        resources_map: dict[
            tuple[UUID, UUID, UUID],
            DocumentRetrievedChunk,
        ] = {}

        for message in messages:
            if isinstance(message, HumanMessage):
                assistant_content = ""
            elif isinstance(message, ToolMessage):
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

            elif (
                isinstance(message, AIMessage)
                and not message.tool_calls
                and not message.text.startswith("Model call limit exceeded")
            ):
                assistant_content = message.text

        return assistant_content, list(resources_map.values())

    def _map_messages_to_langchain(
        self, messages: ConversationMessages
    ) -> list[BaseMessage]:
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
