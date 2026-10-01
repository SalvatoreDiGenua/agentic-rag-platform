from ..services.llm import LLMService
from ..services.fake_llm import FakeLLMService


def get_llm_service() -> LLMService:
    return FakeLLMService()
