from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from ..dependencies.chat import get_chat_service
from ..dependencies.conversation import get_conversation_service
from ..models.chat import ChatResponse
from ..models.conversation import (
    Conversation,
    Conversations,
    ConversationMessage,
    ConversationMessageResponse,
    CreateMessageRequest,
)
from ..services.chat import ChatService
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


@router.post(
    "/{conversation_id}/messages",
    response_model=ConversationMessageResponse,
    tags=["conversations"],
)
def create_message(
    conversation_id: UUID,
    request: CreateMessageRequest,
    conversation_service: ConversationService = Depends(get_conversation_service),
    chat_service: ChatService = Depends(get_chat_service),
) -> ConversationMessageResponse:
    conversation: Conversation | None = conversation_service.get(conversation_id)

    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    user_message: ConversationMessage = conversation_service.add_message(
        conversation_id=conversation_id,
        role="user",
        content=request.content,
    )

    chat_response: ChatResponse = chat_service.chat(
        query=request.content,
        top_k=10,
        visualize=False,
        history=conversation.messages[:-1],
    )

    assistant_message: ConversationMessage = conversation_service.add_message(
        conversation_id=conversation_id,
        role="assistant",
        content=chat_response.answer,
        resources=chat_response.resources,
    )

    return ConversationMessageResponse(
        conversation_id=conversation_id,
        user_message=user_message,
        assistant_message=assistant_message,
    )
