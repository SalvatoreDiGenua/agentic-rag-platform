from functools import lru_cache
from langchain_openai import ChatOpenAI
from .config import get_settings


@lru_cache
def get_open_ai_model() -> ChatOpenAI:
    """Il client è senza stato per richiesta: si crea una volta sola e si
    riusa (come un singleton provided in 'root' in Angular)."""
    settings = get_settings()
    return ChatOpenAI(
        base_url=settings.open_ai_url,
        model=settings.omniroute_model,
        api_key=settings.omniroute_api_key,
    )
