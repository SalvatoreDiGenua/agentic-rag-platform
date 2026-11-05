from uuid import UUID
from sqlalchemy import exists, select
from ...database.document import DocumentChunkModel, DocumentPageModel
from ...models.document import DocumentRetrievedChunk, DocumentRetrievedChunks
from ...database.conversation import (
    ConversationMessageChunkModel,
    ConversationMessageModel,
    ConversationMessageToolTraceModel,
    ConversationModel,
)
from .repository import ConversationRepository
from ...models.conversation import (
    AgentToolStep,
    Conversation,
    ConversationMessage,
    ConversationMessages,
    Conversations,
)
from sqlalchemy.orm import Session, selectinload


class PostgresConversationRepository(ConversationRepository):
    def __init__(self, session: Session):
        self.session = session

    def create(self) -> Conversation:
        conversation_model = ConversationModel()
        self.session.add(conversation_model)
        self.session.commit()
        self.session.refresh(conversation_model)
        return Conversation(
            id=conversation_model.id,
            created_at=conversation_model.created_at,
            messages=[],
        )

    def get_all(self) -> Conversations:
        query = select(ConversationModel).options(
            selectinload(ConversationModel.messages)
        )

        conversation_models = self.session.scalars(query).all()

        return [
            self.__to_domain_conversation(conversation_model)
            for conversation_model in conversation_models
        ]

    def get(self, conversation_id: UUID) -> Conversation | None:
        query = (
            select(ConversationModel)
            .options(selectinload(ConversationModel.messages))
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
        conversation_message_model = ConversationMessageModel(
            conversation_id=conversation_id,
            role=message.role,
            content=message.content,
            verification_status=message.verification_status,
            agent_type=message.agent_type,
            created_at=message.created_at,
        )
        if message.tool_activity:
            conversation_message_model.tool_trace = ConversationMessageToolTraceModel(
                steps=[step.model_dump(mode="json") for step in message.tool_activity],
            )

        try:
            self.session.add(conversation_message_model)
            self.session.flush()

            self.__add_conversation_message_chunks(
                conversation_message_model=conversation_message_model,
                document_retrieved_chunks=message.resources,
            )

            self.session.commit()
            self.session.refresh(conversation_message_model)

        except Exception:
            self.session.rollback()
            raise

        return self.__to_domain_conversation_message(conversation_message_model)

    def get_messages(self, conversation_id: UUID) -> ConversationMessages:
        query = (
            select(ConversationMessageModel)
            .options(
                selectinload(ConversationMessageModel.chunk_links)
                .selectinload(ConversationMessageChunkModel.chunk)
                .selectinload(DocumentChunkModel.page)
                .selectinload(DocumentPageModel.document)
            )
            .where(ConversationMessageModel.conversation_id == conversation_id)
            .order_by(ConversationMessageModel.created_at.asc())
        )

        conversation_messsages_model = self.session.scalars(query).all()

        return [
            self.__to_domain_conversation_message(conversation_message_model)
            for conversation_message_model in conversation_messsages_model
        ]

    def __add_conversation_message_chunks(
        self,
        conversation_message_model: ConversationMessageModel,
        document_retrieved_chunks: DocumentRetrievedChunks,
    ) -> None:
        for resource in document_retrieved_chunks:
            conversation_message_chunk_model = ConversationMessageChunkModel(
                message_id=conversation_message_model.id,
                chunk_id=resource.chunk_id,
                score=resource.score,
            )

            self.session.add(conversation_message_chunk_model)

    def __to_domain_conversation(
        self,
        conversation_model: ConversationModel,
    ) -> Conversation:
        return Conversation(
            id=conversation_model.id,
            created_at=conversation_model.created_at,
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
                )
            )

        trace = conversation_message_model.tool_trace
        return ConversationMessage(
            id=conversation_message_model.id,
            conversation_id=conversation_message_model.conversation_id,
            content=conversation_message_model.content,
            role=conversation_message_model.role,
            resources=resources,
            tool_activity=[AgentToolStep.model_validate(step) for step in trace.steps]
            if trace
            else [],
            created_at=conversation_message_model.created_at,
            verification_status=conversation_message_model.verification_status,
            agent_type=conversation_message_model.agent_type,
        )
