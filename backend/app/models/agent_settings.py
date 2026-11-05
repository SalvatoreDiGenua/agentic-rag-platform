from enum import StrEnum

from pydantic import BaseModel


class AgentType(StrEnum):
    LANGCHAIN = "langchain"
    LANGGRAPH = "langgraph"


class AgentSettings(BaseModel):
    active_agent: AgentType
