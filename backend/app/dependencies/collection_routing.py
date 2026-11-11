from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from ..config import Settings
from ..models.collection_routing import CollectionRoutingDecision
from ..repositories.collection import CollectionRepository
from ..repositories.conversation.repository import ConversationRepository
from ..services.collection_routing import CollectionRoutingService
from .config import get_settings
from .conversation import get_conversation_repository
from .database import get_session
from .open_ai_model import build_open_ai_model


def get_collection_routing_service(
    session: Annotated[Session, Depends(get_session)],
    conversations: Annotated[
        ConversationRepository, Depends(get_conversation_repository)
    ],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CollectionRoutingService:
    def classifier():
        return build_open_ai_model(
            settings, timeout=30, max_retries=0
        ).with_structured_output(CollectionRoutingDecision, method="function_calling")

    return CollectionRoutingService(
        CollectionRepository(session),
        conversations,
        classifier,
        model_name=settings.omniroute_model,
    )
