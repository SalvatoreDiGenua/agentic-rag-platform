from fastapi import Depends

from ..config import Settings, get_settings
from ..services.llm import LLMService
from ..services.omniroute_llm import OmnirouteLLMService


def get_llm_service(settings: Settings = Depends(get_settings)) -> LLMService:
    return OmnirouteLLMService(
        url=settings.omniroute_url,
        api_key=settings.omniroute_api_key,
        model=settings.omniroute_model,
    )
