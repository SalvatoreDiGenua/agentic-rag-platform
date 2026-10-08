from uuid import UUID

from sqlalchemy import exists, select
from ..database.conversation import ConversationMessageModel, ConversationModel
from .conversation import ConversationRepository
from ..models.conversation import (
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
            self._to_domain_conversation(conversation_model)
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

        return self._to_domain_conversation(conversation_model)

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

    def exsist(self, conversation_id: UUID) -> bool:
        query = select(
            exists(ConversationModel).where(ConversationModel.id == conversation_id)
        )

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
        )
        self.session.add(conversation_message_model)
        self.session.commit()
        self.session.refresh(conversation_message_model)
        return self._to_domain_conversation_message(conversation_message_model)

    def get_messages(self, conversation_id: UUID) -> ConversationMessages:
        query = (
            select(ConversationMessageModel)
            .where(ConversationMessageModel.conversation_id == conversation_id)
            .order_by(ConversationMessageModel.created_at.asc())
        )

        conversation_messsages_model = self.session.scalars(query).all()

        return [
            self._to_domain_conversation_message(conversation_message_model)
            for conversation_message_model in conversation_messsages_model
        ]

    def _to_domain_conversation(
        self,
        conversation_model: ConversationModel,
    ) -> Conversation:
        return Conversation(
            id=conversation_model.id,
            created_at=conversation_model.created_at,
            messages=[
                self._to_domain_conversation_message(conversation_message_model)
                for conversation_message_model in conversation_model.messages
            ],
        )

    def _to_domain_conversation_message(
        self,
        conversation_message_model: ConversationMessageModel,
    ) -> ConversationMessage:
        return ConversationMessage(
            id=conversation_message_model.id,
            conversation_id=conversation_message_model.conversation_id,
            content=conversation_message_model.content,
            role=conversation_message_model.role,
            resources=[],
            created_at=conversation_message_model.created_at,
        )
