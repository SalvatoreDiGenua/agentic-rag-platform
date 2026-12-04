# Il contratto di generazione isola il chiamante dal gateway usato per inviare i prompt
# al modello.

from abc import ABC, abstractmethod


class LLMService(ABC):
    @abstractmethod
    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
    ) -> str: ...
