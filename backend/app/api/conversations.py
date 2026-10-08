from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from ..dependencies.conversation import get_conversation_service
from ..models.conversation import (
    Conversation,
    Conversations,
    ConversationMessageResponse,
    CreateMessageRequest,
)
from ..services.conversation import ConversationService

router = APIRouter()


@router.post(
    "",
    response_model=Conversation,
    status_code=status.HTTP_201_CREATED,
    tags=["conversations"],
)
def create_conversation(
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> Conversation:
    return conversation_service.create()


@router.get(
    "",
    response_model=Conversations,
    status_code=status.HTTP_200_OK,
    tags=["conversations"],
)
def get_all_conversations(
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> Conversations:
    return conversation_service.get_all()


@router.get(
    "/{conversation_id}",
    response_model=Conversation,
    tags=["conversations"],
)
def get_conversation(
    conversation_id: UUID,
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> Conversation:
    conversation = conversation_service.get(conversation_id)

    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    return conversation


@router.delete(
    "/{conversation_id}",
    response_model=bool,
    tags=["conversations"],
)
def delete_conversation(
    conversation_id: UUID,
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> bool:
    return conversation_service.delete(conversation_id)


@router.post(
    "/{conversation_id}/messages",
    response_model=ConversationMessageResponse,
    tags=["conversations"],
)
def add_message(
    conversation_id: UUID,
    request: CreateMessageRequest,
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> ConversationMessageResponse:
    conversation_exists: bool = conversation_service.exsist(conversation_id)

    if conversation_exists is False:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    user_message, assistant_message = conversation_service.add_message_with_agent(
        conversation_id=conversation_id,
        content=request.query,
    )

    return ConversationMessageResponse(
        conversation_id=conversation_id,
        user_message=user_message,
        assistant_message=assistant_message,
    )
