from uuid import UUID

from sqlalchemy import select
from ..database.conversation import ConversationMessageModel, ConversationModel
from .conversation import ConversationRepository
from ..models.conversation import (
    Conversation,
    ConversationMessage,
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
            self._to_domain(conversation_model)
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

        return self._to_domain(conversation_model)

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
        return ConversationMessage(
            id=conversation_message_model.id,
            conversation_id=conversation_message_model.conversation_id,
            content=conversation_message_model.content,
            role=conversation_message_model.role,
            resources=[],
            created_at=conversation_message_model.created_at,
        )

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

    def _to_domain(
        self,
        conversation_model: ConversationModel,
    ) -> Conversation:
        return Conversation(
            id=conversation_model.id,
            created_at=conversation_model.created_at,
            messages=[
                ConversationMessage(
                    id=message_model.id,
                    conversation_id=message_model.conversation_id,
                    created_at=message_model.created_at,
                    content=message_model.content,
                    role=message_model.role,
                    resources=[],
                )
                for message_model in conversation_model.messages
            ],
        )
