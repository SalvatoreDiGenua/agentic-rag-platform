from functools import lru_cache
from langchain_openai import ChatOpenAI
from ..config import Settings
from .config import get_settings


def build_open_ai_model(
    settings: Settings,
    *,
    model: str | None = None,
    timeout: float = 120,
    max_retries: int = 2,
) -> ChatOpenAI:
    extra = (
        {"reasoning_effort": settings.llm_reasoning_effort}
        if settings.llm_reasoning_effort
        else {}
    )
    return ChatOpenAI(
        base_url=settings.open_ai_url,
        model=model or settings.omniroute_model,
        api_key=settings.omniroute_api_key,
        timeout=timeout,
        max_retries=max_retries,
        **extra,
    )


@lru_cache
def get_open_ai_model() -> ChatOpenAI:
    return build_open_ai_model(get_settings())
