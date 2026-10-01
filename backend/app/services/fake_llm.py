from .llm import LLMService


class FakeLLMService(LLMService):

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
    ) -> str:
        return "fake response"
