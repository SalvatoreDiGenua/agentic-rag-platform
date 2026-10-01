from pydantic import BaseModel
from ..models.document import DocumentRetrievedChunk


class RetrievalRequest(BaseModel):
    query: str
    top_k: int


class RetrievalResponse(BaseModel):
    chunks: list[DocumentRetrievedChunk]
    total: int
    query: str
    processing_time_ms: float
