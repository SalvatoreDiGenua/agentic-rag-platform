from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from ..models.types import NonEmptyString
from ..models.document import Document
from ..dependencies.conversation import get_conversation_service
from ..dependencies.document import get_document_service
from ..models.conversation import (
    Conversation,
    Conversations,
    ConversationMessageResponse,
)
from ..services.conversation import ConversationService
from ..services.document import DocumentService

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
async def add_message(
    conversation_id: UUID,
    query: Annotated[NonEmptyString, Form()],
    file: Annotated[UploadFile | None, File()] = None,
    conversation_service: ConversationService = Depends(get_conversation_service),
    document_service: DocumentService = Depends(get_document_service),
) -> ConversationMessageResponse:
    if not await run_in_threadpool(conversation_service.exists, conversation_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    document = await document_service.to_domain_document(file)
    if document is not None:
        await run_in_threadpool(
            document_service.insert,
            Document(name=document.name, content=document.content, uploaded_at=None),
        )

    user_message, assistant_message = await run_in_threadpool(
        conversation_service.add_message_with_agent,
        conversation_id=conversation_id,
        content=query,
    )

    return ConversationMessageResponse(
        conversation_id=conversation_id,
        user_message=user_message,
        assistant_message=assistant_message,
        verification_status=conversation_service.agent.context.verification_status,
        claim_evidence=conversation_service.agent.context.verified_claims,
    )
