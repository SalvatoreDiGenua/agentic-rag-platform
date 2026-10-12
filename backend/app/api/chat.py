from typing import Annotated
from fastapi import APIRouter, Depends, File, Form, UploadFile
from ..models.chat import ChatResponse
from ..models.document import Document
from ..services.chat import ChatService
from ..services.document import DocumentService
from ..dependencies.chat import get_chat_service
from ..dependencies.document import get_document_service

router = APIRouter()


@router.post("", tags=["chat"], response_model=ChatResponse)
async def chat(
    query: Annotated[str, Form()],
    top_k: Annotated[int, Form()] = 10,
    visualize: Annotated[bool, Form()] = False,
    file: Annotated[UploadFile | None, File()] = None,
    chat_service: ChatService = Depends(get_chat_service),
    document_service: DocumentService = Depends(get_document_service),
) -> ChatResponse:

    document = await document_service.to_domain_document(file)

    if document is not None:
        document_service.insert(
            Document(
                name=document.name,
                content=document.content,
                uploaded_at=None,
            )
        )

    return chat_service.chat(
        query=query,
        top_k=top_k,
        visualize=visualize,
    )
