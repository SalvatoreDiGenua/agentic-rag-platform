# La factory condivide la configurazione del gateway e lascia ai chiamanti la scelta dei
# limiti per ciascun uso.

from functools import lru_cache

from langchain_openai import ChatOpenAI

from ..config import Settings, get_settings


def build_open_ai_model(
    settings: Settings,
    *,
    model: str | None = None,
    timeout: float = 120,
    max_retries: int = 2,
    max_tokens: int | None = None,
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
        **({"max_tokens": max_tokens} if max_tokens is not None else {}),
        **extra,
    )


@lru_cache
def get_open_ai_model() -> ChatOpenAI:
    return build_open_ai_model(get_settings())
