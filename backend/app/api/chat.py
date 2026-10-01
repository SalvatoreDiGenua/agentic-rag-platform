from fastapi import APIRouter, Depends
from ..models.chat import ChatRequest, ChatResponse
from ..services.chat import ChatService
from ..dependencies.chat import get_chat_service

router = APIRouter()


@router.post("", tags=["chat"], response_model=ChatResponse)
def chat(request: ChatRequest, chat_service: ChatService = Depends(get_chat_service)):
    return chat_service.chat(query=request.query, top_k=request.top_k)
