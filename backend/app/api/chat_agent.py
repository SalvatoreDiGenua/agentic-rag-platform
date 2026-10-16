from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from ..dependencies.chat_agent import get_chat_agent_service
from ..dependencies.document import get_document_service
from ..models.conversation import ConversationMessageResponse
from ..models.document import Document
from ..models.types import NonEmptyString
from ..services.chat_agent import ChatAgentService
from ..services.document import DocumentService

router = APIRouter()


@router.post("", response_model=ConversationMessageResponse, tags=["chat-agent"])
async def chat_agent(
    query: Annotated[NonEmptyString, Form()],
    conversation_id: Annotated[UUID | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
    chat_agent_service: ChatAgentService = Depends(get_chat_agent_service),
    document_service: DocumentService = Depends(get_document_service),
) -> ConversationMessageResponse:
    """Creates a conversation for a new chat, or continues an existing one."""
    if conversation_id is not None and not chat_agent_service.exists(conversation_id):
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

    if conversation_id is None:
        conversation = await run_in_threadpool(chat_agent_service.create_conversation)
        conversation_id = conversation.id

    user_message, assistant_message = await run_in_threadpool(
        chat_agent_service.add_message_with_agent,
        conversation_id=conversation_id,
        content=query,
    )

    return ConversationMessageResponse(
        conversation_id=conversation_id,
        user_message=user_message,
        assistant_message=assistant_message,
    )
