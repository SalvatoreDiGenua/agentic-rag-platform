from fastapi import Depends
from langchain_openai import ChatOpenAI

from ..services.validation import ValidationService
from .open_ai_model import get_open_ai_model


def get_validation_service(
    open_ai_model: ChatOpenAI = Depends(get_open_ai_model),
) -> ValidationService:
    return ValidationService.from_model(open_ai_model)
