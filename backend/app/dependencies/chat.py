from fastapi import Depends
from ..services.chat import ChatService
from .retrieval import get_retrieval_service
from .llm import get_llm_service
from ..services.retrieval import RetrievalService
from ..services.llm import LLMService


def get_chat_service(
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
    llm_service: LLMService = Depends(get_llm_service),
) -> ChatService:
    return ChatService(retrieval_service=retrieval_service, llm_service=llm_service)
