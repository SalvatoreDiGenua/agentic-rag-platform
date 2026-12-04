# Il contratto distingue la modalità richiesta da quella effettiva, ad esempio quando il
# grafo è indisponibile.
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from ..models.document import DocumentRetrievedChunk
from .types import NonEmptyString


class RetrievalMode(StrEnum):
    VECTOR = "vector"
    GRAPH = "graph"
    HYBRID = "hybrid"


type RetrievalChannel = Literal["vector", "graph"]


class RetrievalRequest(BaseModel):
    query: NonEmptyString
    top_k: int = Field(default=10, ge=1, le=50)
    rerank: bool = False


class RetrievalResponse(BaseModel):
    chunks: list[DocumentRetrievedChunk]
    total: int
    query: str
    processing_time_ms: float
    retrieval_mode: RetrievalMode = RetrievalMode.VECTOR
    effective_mode: RetrievalMode = RetrievalMode.VECTOR
    graph_status: str | None = None
    channels: dict[UUID, list[RetrievalChannel]] = Field(default_factory=dict)
