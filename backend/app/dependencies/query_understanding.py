from typing import Annotated

from fastapi import Depends

from ..config import Settings
from ..services.query_understanding import QueryUnderstandingService
from .config import get_settings
from .open_ai_model import build_open_ai_model


def get_query_understanding_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> QueryUnderstandingService | None:
    if not settings.query_understanding_enabled:
        return None
    return QueryUnderstandingService(
        lambda: build_open_ai_model(
            settings.model_copy(update={"llm_reasoning_effort": "low"}),
            timeout=8,
            max_retries=0,
            max_tokens=768,
        )
    )
