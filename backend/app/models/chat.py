from pydantic import BaseModel
from ..models.document import DocumentRetrievedChunk


class ChatRequest(BaseModel):
    query: str
    top_k: int


class ChatResponse(BaseModel):
    query: str
    answer: str
    resources: list[DocumentRetrievedChunk]
