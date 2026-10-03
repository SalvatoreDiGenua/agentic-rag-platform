from fastapi import Depends
from langchain_openai import ChatOpenAI
from ..config import Settings
from .config import get_settings


def get_open_ai_model(settings: Settings = Depends(get_settings)) -> ChatOpenAI:
    return ChatOpenAI(
        base_url=settings.open_ai_url,
        model=settings.omniroute_model,
        api_key=settings.omniroute_api_key,
    )
