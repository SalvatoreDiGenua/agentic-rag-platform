import httpx
from .llm import LLMService


class OmnirouteLLMService(LLMService):

    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
    ) -> str:

        if not self.api_key:
            raise RuntimeError("OMNIROUTE_API_KEY is not configured")

        response = httpx.post(
            "http://localhost:20128/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": f"{self.model}",
                "messages": [
                    {
                        "role": "system",
                        "content": system_prompt,
                    },
                    {
                        "role": "user",
                        "content": user_prompt,
                    },
                ],
                "temperature": temperature,
            },
            timeout=120.0,
        )

        response.raise_for_status()

        data = response.json()

        return data["choices"][0]["message"]["content"]
