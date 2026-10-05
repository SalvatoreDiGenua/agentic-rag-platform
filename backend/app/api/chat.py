from fastapi import APIRouter, Depends
from ..models.chat import ChatResponse
from ..models.types import NonEmptyString
from ..services.chat import ChatService
from ..dependencies.chat import get_chat_service

router = APIRouter()


@router.post("", tags=["chat"], response_model=ChatResponse)
def chat(
    query: NonEmptyString,
    top_k: int = 10,
    visualize: bool = False,
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatResponse:
    return chat_service.chat(query=query, top_k=top_k, visualize=visualize)
