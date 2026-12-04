# L'interpretazione propone una ricerca principale e una variante di recupero. La
# traccia registra i tentativi effettivi.
from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    StringConstraints,
    field_validator,
)

from .retrieval import RetrievalMode

NonemptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
EntityLabel = Annotated[NonemptyString, StringConstraints(max_length=120)]
PlannerStatus = Literal["not_called", "success", "fallback"]


class EntityCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    uri: NonemptyString
    labels: list[EntityLabel] = Field(min_length=1, max_length=3)
    description: str | None = Field(default=None, max_length=160)


class QueryVariant(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: NonemptyString = Field(
        max_length=512,
        description="Search formulation using matching candidate canonical labels where appropriate.",
    )
    entity_ids: list[NonemptyString] = Field(
        default_factory=list,
        max_length=8,
        description="Selected existing candidate identifiers in relevance order. Include supplied "
        "IDs for clear semantic matches, including language or acronym variants; never invent IDs.",
    )
    intent: Literal["search", "definition"] = "search"

    @field_validator("entity_ids", mode="before")
    @classmethod
    def unique_entity_ids(cls, value):
        if not isinstance(value, list) or not all(
            isinstance(item, str) for item in value
        ):
            return value
        return list(dict.fromkeys(item.strip() for item in value))


class QueryInterpretation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    standalone_question: NonemptyString = Field(max_length=4000)
    primary: QueryVariant
    recovery: QueryVariant | None = None
    clarification_question: NonemptyString | None = Field(default=None, max_length=300)

    # Observations belong to this result, never to a shared service or LLM schema.
    _planner_status: PlannerStatus = PrivateAttr(default="not_called")
    _planner_duration_ms: float = PrivateAttr(default=0.0)

    @property
    def planner_status(self) -> PlannerStatus:
        return self._planner_status

    @property
    def planner_duration_ms(self) -> float:
        return self._planner_duration_ms


SearchKnowledgeBaseSearchMode = Literal["strict", "normal", "relaxed"]


@dataclass
class SearchAttempt:
    query: str
    entity_ids: tuple[str, ...]
    requested_mode: RetrievalMode
    effective_mode: RetrievalMode
    graph_status: str | None
    chunk_ids: tuple[UUID, ...]
    elapsed_ms: float
    intent: Literal["search", "definition"] = "search"
    depth: SearchKnowledgeBaseSearchMode = "normal"


@dataclass
class SearchDecision:
    variant: QueryVariant | None
    depth: SearchKnowledgeBaseSearchMode
    stop_reason: str | None = None
