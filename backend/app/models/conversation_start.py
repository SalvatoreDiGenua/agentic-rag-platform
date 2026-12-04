# L'avvio di una conversazione accetta una raccolta indicata dall'utente oppure una
# domanda per sceglierla.
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .collection_routing import CollectionRoutingCandidate, RoutingMode, RoutingStatus
from .conversation import Conversation
from .types import NonEmptyString


class StartConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: NonEmptyString = Field(max_length=10000)
    mode: RoutingMode = "automatic"
    collection_id: UUID | None = None

    @model_validator(mode="after")
    def validate_selection(self) -> Self:
        if self.mode == "automatic" and self.collection_id is not None:
            raise ValueError("Automatic routing cannot specify a collection")
        return self


class StartConversationResult(BaseModel):
    status: RoutingStatus
    conversation: Conversation | None = None
    candidates: list[CollectionRoutingCandidate] = Field(default_factory=list)
    reason: str
    mode: RoutingMode
    model: str | None = None
    elapsed_ms: float = Field(ge=0)
