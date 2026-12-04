# La chat senza storico indicizza l'eventuale allegato nella raccolta della ricerca
# prima di generare la risposta.
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.concurrency import run_in_threadpool

from ..dependencies.chat import get_chat_service
from ..dependencies.document import get_document_service
from ..models.chat import ChatResponse
from ..models.document import Document
from ..models.types import NonEmptyString
from ..services.chat import ChatService
from ..services.document import DocumentService

router = APIRouter()


@router.post("", tags=["chat"], response_model=ChatResponse)
async def chat(
    query: Annotated[NonEmptyString, Form()],
    top_k: Annotated[int, Form(ge=1, le=50)] = 10,
    visualize: Annotated[bool, Form()] = False,
    file: Annotated[UploadFile | None, File()] = None,
    chat_service: ChatService = Depends(get_chat_service),
    document_service: DocumentService = Depends(get_document_service),
) -> ChatResponse:

    document = await document_service.to_domain_document(file)

    if document is not None:
        await run_in_threadpool(
            document_service.insert,
            Document(
                name=document.name,
                content=document.content,
                uploaded_at=None,
                collection_id=chat_service.retrieval_service.collection_id,
            ),
        )

    return await run_in_threadpool(
        chat_service.chat,
        query=query,
        top_k=top_k,
        visualize=visualize,
    )
