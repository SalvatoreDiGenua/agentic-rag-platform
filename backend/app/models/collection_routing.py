# La traccia di instradamento conserva candidati e decisione per spiegare la scelta
# della raccolta.
"""Metadata-only routing contracts shared by startup and persisted traces."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

RoutingMode = Literal["automatic", "manual"]
RoutingStatus = Literal["selected", "ambiguous", "no_match", "unavailable"]


class CollectionRoutingCandidate(BaseModel):
    collection_id: UUID | None
    name: str
    description: str | None = None
    keywords: list[str] = Field(default_factory=list)
    document_count: int


class CollectionRoutingDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: Literal["selected", "ambiguous", "no_match"]
    collection_id: UUID | None = None
    candidate_ids: list[UUID | None] = Field(default_factory=list, max_length=5)
    reason: str = Field(min_length=1, max_length=500)


class ConversationRoutingTrace(BaseModel):
    mode: RoutingMode
    reason: str
    model: str | None = None
    elapsed_ms: float = Field(ge=0)
    candidate_ids: list[UUID | None] = Field(default_factory=list)
