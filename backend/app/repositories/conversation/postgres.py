from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, func, select, tuple_
from sqlalchemy.orm import Session, selectinload

from ...database.conversation import (
    ConversationMessageChunkModel,
    ConversationMessageModel,
    ConversationMessageToolTraceModel,
    ConversationModel,
    ConversationRoutingDecisionModel,
)
from ...database.document import DocumentChunkModel, DocumentModel, DocumentPageModel
from ...models.collection_routing import ConversationRoutingTrace
from ...models.conversation import (
    AgentToolStep,
    Conversation,
    ConversationHistoryItem,
    ConversationMessage,
    ConversationMessages,
    Conversations,
    citation_fragments,
)
from ...models.document import (
    DocumentRetrievedChunk,
    DocumentRetrievedChunks,
    DocumentSourceSpan,
)
from .repository import ConversationRepository

# Le relazioni vengono caricate in anticipo per ricostruire le citazioni senza una query
# per ogni fonte.
_MESSAGE_RESOURCES = (
    selectinload(ConversationMessageModel.chunk_links)
    .joinedload(ConversationMessageChunkModel.chunk)
    .load_only(DocumentChunkModel.text, DocumentChunkModel.source_spans)
    .joinedload(DocumentChunkModel.page)
    .load_only(DocumentPageModel.page_number)
    .joinedload(DocumentPageModel.document)
    .load_only(DocumentModel.name)
)


class PostgresConversationRepository(ConversationRepository):
    def __init__(self, session: Session):
        self.session = session

    def create(
        self,
        collection_id: UUID | None = None,
        *,
        routing: ConversationRoutingTrace | None = None,
    ) -> Conversation:
        conversation_model = ConversationModel(collection_id=collection_id)
        if routing is not None:
            conversation_model.routing_decision = ConversationRoutingDecisionModel(
                details=routing.model_dump(mode="json")
            )
        self.session.add(conversation_model)
        self.session.commit()
        self.session.refresh(conversation_model)
        return Conversation(
            id=conversation_model.id,
            created_at=conversation_model.created_at,
            messages=[],
            collection_id=conversation_model.collection_id,
            routing=routing,
        )

    def get_all(self, collection_id: UUID | None = None) -> Conversations:
        query = select(ConversationModel).options(
            selectinload(ConversationModel.messages).options(_MESSAGE_RESOURCES)
        )
        if collection_id is not None:
            query = query.where(ConversationModel.collection_id == collection_id)

        conversation_models = self.session.scalars(query).all()

        return [
            self.__to_domain_conversation(conversation_model)
            for conversation_model in conversation_models
        ]

    def list_history(
        self,
        collection_id: UUID | None,
        *,
        limit: int,
        before: tuple[datetime, UUID] | None = None,
    ) -> list[ConversationHistoryItem]:
        conversation = ConversationModel
        query = select(
            conversation.id, conversation.collection_id, conversation.created_at
        )
        if collection_id is not None:
            query = query.where(conversation.collection_id == collection_id)
        if before is not None:
            query = query.where(
                tuple_(conversation.created_at, conversation.id) < before
            )
        # La coppia data e ID ordina anche le conversazioni create nello stesso istante.
        page = (
            query.order_by(conversation.created_at.desc(), conversation.id.desc())
            .limit(limit)
            .subquery()
        )

        message = ConversationMessageModel
        first_question = (
            select(message.content)
            .where(message.conversation_id == page.c.id, message.role == "user")
            .order_by(message.created_at, message.id)
            .limit(1)
            .scalar_subquery()
        )
        last_reply = (
            select(func.substr(message.content, 1, 240))
            .where(message.conversation_id == page.c.id, message.role == "assistant")
            .order_by(message.created_at.desc(), message.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        rows = self.session.execute(
            select(
                page.c.id,
                page.c.collection_id,
                page.c.created_at,
                first_question,
                last_reply,
            ).order_by(page.c.created_at.desc(), page.c.id.desc())
        )
        return [
            ConversationHistoryItem(
                id=identifier,
                collection_id=collection,
                created_at=created_at,
                title=(question or "").strip()[:80] or None,
                preview=reply or "",
            )
            for identifier, collection, created_at, question, reply in rows
        ]

    def get(self, conversation_id: UUID) -> Conversation | None:
        query = (
            select(ConversationModel)
            .options(
                selectinload(ConversationModel.messages).options(_MESSAGE_RESOURCES)
            )
            .where(ConversationModel.id == conversation_id)
        )

        conversation_model = self.session.scalars(query).one_or_none()

        if conversation_model is None:
            return None

        return self.__to_domain_conversation(conversation_model)

    def delete(self, conversation_id: UUID) -> bool:
        conversation_model = self.session.get(
            entity=ConversationModel,
            ident=conversation_id,
        )
        if conversation_model is None:
            return False

        self.session.delete(conversation_model)
        self.session.commit()

        return True

    def exists(self, conversation_id: UUID) -> bool:
        query = select(exists().where(ConversationModel.id == conversation_id))

        result = self.session.scalar(query)
        if result is None:
            return False

        return result

    def add_message(
        self, conversation_id: UUID, message: ConversationMessage
    ) -> ConversationMessage:
        chunk_scores = {
            resource.chunk_id: resource.score for resource in message.resources
        }
        # Ogni frammento citato deve appartenere alla collezione scelta all'avvio della
        # conversazione.
        if chunk_scores:
            conversation = self.session.get(ConversationModel, conversation_id)
            if conversation is None:
                raise LookupError("Conversation not found")
            allowed = set(
                self.session.scalars(
                    select(DocumentChunkModel.id)
                    .join(DocumentPageModel)
                    .join(DocumentModel)
                    .where(
                        DocumentChunkModel.id.in_(chunk_scores),
                        DocumentModel.collection_id == conversation.collection_id,
                    )
                )
            )
            if allowed != set(chunk_scores):
                raise ValueError(
                    "Citation chunks must belong to the conversation collection"
                )
        conversation_message_model = ConversationMessageModel(
            conversation_id=conversation_id,
            role=message.role,
            content=message.content,
            verification_status=message.verification_status,
            agent_type=message.agent_type,
            created_at=message.created_at,
            chunk_links=[
                ConversationMessageChunkModel(chunk_id=chunk_id, score=score)
                for chunk_id, score in chunk_scores.items()
            ],
        )
        if message.tool_activity:
            conversation_message_model.tool_trace = ConversationMessageToolTraceModel(
                steps=[step.model_dump(mode="json") for step in message.tool_activity],
            )

        try:
            self.session.add(conversation_message_model)
            self.session.commit()
            self.session.refresh(conversation_message_model)

        except Exception:
            self.session.rollback()
            raise

        return self.__to_domain_conversation_message(conversation_message_model)

    def get_messages(self, conversation_id: UUID) -> ConversationMessages:
        query = (
            select(ConversationMessageModel)
            .options(_MESSAGE_RESOURCES)
            .where(ConversationMessageModel.conversation_id == conversation_id)
            .order_by(ConversationMessageModel.created_at.asc())
        )

        conversation_messsages_model = self.session.scalars(query).all()

        return [
            self.__to_domain_conversation_message(conversation_message_model)
            for conversation_message_model in conversation_messsages_model
        ]

    def __to_domain_conversation(
        self,
        conversation_model: ConversationModel,
    ) -> Conversation:
        return Conversation(
            id=conversation_model.id,
            created_at=conversation_model.created_at,
            collection_id=conversation_model.collection_id,
            routing=(
                ConversationRoutingTrace.model_validate(
                    conversation_model.routing_decision.details
                )
                if conversation_model.routing_decision is not None
                else None
            ),
            messages=[
                self.__to_domain_conversation_message(conversation_message_model)
                for conversation_message_model in conversation_model.messages
            ],
        )

    def __to_domain_conversation_message(
        self,
        conversation_message_model: ConversationMessageModel,
    ) -> ConversationMessage:
        resources: DocumentRetrievedChunks = []

        for link in conversation_message_model.chunk_links:
            chunk = link.chunk
            page = chunk.page
            document = page.document

            resources.append(
                DocumentRetrievedChunk(
                    document_id=document.id,
                    document_name=document.name,
                    page_id=page.id,
                    page_number=page.page_number,
                    chunk_id=chunk.id,
                    text=chunk.text,
                    score=link.score,
                    source_spans=[
                        DocumentSourceSpan.model_validate(span)
                        for span in chunk.source_spans
                    ],
                )
            )

        trace = conversation_message_model.tool_trace
        return ConversationMessage(
            id=conversation_message_model.id,
            conversation_id=conversation_message_model.conversation_id,
            content=conversation_message_model.content,
            role=conversation_message_model.role,
            resources=list(citation_fragments(resources)),
            tool_activity=(
                [AgentToolStep.model_validate(step) for step in trace.steps]
                if trace
                else []
            ),
            created_at=conversation_message_model.created_at,
            verification_status=conversation_message_model.verification_status,
            agent_type=conversation_message_model.agent_type,
        )
