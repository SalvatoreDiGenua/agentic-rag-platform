# L'adattatore invia i prompt al gateway OmniRoute e controlla che la risposta contenga
# testo utilizzabile.

import httpx
from langchain_openai import ChatOpenAI
from openai import APIStatusError
from pydantic import SecretStr

from .llm import LLMService


class OmnirouteLLMService(LLMService):
    def __init__(self, url: str, api_key: SecretStr, model: str):
        self.url = url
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

        def route(request: httpx.Request) -> None:
            # OMNIROUTE_URL is a full endpoint, including custom paths/queries.
            request.url = httpx.URL(self.url)

        try:
            with httpx.Client(event_hooks={"request": [route]}) as client:
                answer = (
                    ChatOpenAI(
                        base_url=self.url,
                        api_key=self.api_key,
                        model=self.model,
                        timeout=120,
                        max_retries=0,
                        use_responses_api=False,
                        http_client=client,
                    )
                    .invoke(
                        [("system", system_prompt), ("human", user_prompt)],
                        temperature=temperature,
                    )
                    .text
                )
        except APIStatusError as exc:
            raise APIStatusError(
                "LLM gateway request failed.", response=exc.response, body=None
            ) from None
        except (IndexError, TypeError, ValueError):
            raise ValueError("LLM gateway returned an invalid completion.") from None
        if not answer.strip():
            raise ValueError("LLM gateway returned no answer text.")
        return answer
