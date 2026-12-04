from typing import Annotated

from fastapi import Depends

from ..config import Settings, get_settings
from ..services.open_ai_model import build_open_ai_model
from ..services.query_understanding import QueryUnderstandingService


def get_query_understanding_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> QueryUnderstandingService | None:
    if not settings.query_understanding_enabled:
        return None
    # La pianificazione è facoltativa e usa un modello creato al bisogno con budget e
    # timeout contenuti.
    return QueryUnderstandingService(
        lambda: build_open_ai_model(
            settings.model_copy(update={"llm_reasoning_effort": "low"}),
            timeout=8,
            max_retries=0,
            max_tokens=768,
        )
    )
