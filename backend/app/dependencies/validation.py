from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from langchain_openai import ChatOpenAI

from ..config import get_settings
from ..services.open_ai_model import build_open_ai_model, get_open_ai_model
from ..services.validation import ValidationService


@lru_cache
def get_grounding_model() -> ChatOpenAI:
    settings = get_settings()
    if settings.grounding_reasoning_effort is not None:
        settings = settings.model_copy(
            update={"llm_reasoning_effort": settings.grounding_reasoning_effort}
        )
    # Il modello condiviso basta in assenza di impostazioni specifiche per la verifica
    # delle fonti.
    if settings.grounding_timeout_seconds is None:
        if settings.grounding_model or settings.grounding_reasoning_effort is not None:
            return build_open_ai_model(settings, model=settings.grounding_model)
        return get_open_ai_model()

    return build_open_ai_model(
        settings,
        model=settings.grounding_model,
        timeout=settings.grounding_timeout_seconds,
        max_retries=0,
    )


def get_validation_service(
    grounding_model: Annotated[ChatOpenAI, Depends(get_grounding_model)],
    open_ai_model: ChatOpenAI = Depends(get_open_ai_model),
) -> ValidationService:
    return ValidationService.from_model(open_ai_model, grounding_model=grounding_model)
