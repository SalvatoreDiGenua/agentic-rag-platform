from pydantic import BaseModel, Field
from ..models.document import DocumentRetrievedChunk
from .types import NonEmptyString


class RetrievalRequest(BaseModel):
    query: NonEmptyString
    top_k: int = Field(default=10, ge=1, le=50)


class RetrievalResponse(BaseModel):
    chunks: list[DocumentRetrievedChunk]
    total: int
    query: str
    processing_time_ms: float
