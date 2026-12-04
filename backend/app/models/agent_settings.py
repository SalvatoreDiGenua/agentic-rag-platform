# Il contratto delle impostazioni consente di aggiornare separatamente il tipo di agente
# e il retrieval.
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, model_validator

from .retrieval import RetrievalMode


class AgentType(StrEnum):
    LANGCHAIN = "langchain"
    LANGGRAPH = "langgraph"


class AgentSettings(BaseModel):
    active_agent: AgentType
    retrieval_mode: RetrievalMode


class AgentSettingsUpdate(BaseModel):
    active_agent: AgentType | None = None
    retrieval_mode: RetrievalMode | None = None

    @model_validator(mode="after")
    def require_setting(self) -> Self:
        if self.active_agent is None and self.retrieval_mode is None:
            raise ValueError("Provide at least one setting.")
        return self
