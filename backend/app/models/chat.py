from pydantic import BaseModel
from typing import Optional
from ..models.document import DocumentRetrievedChunk


class ChatResponse(BaseModel):
    query: str
    answer: str
    resources: list[DocumentRetrievedChunk]
    visualization: Optional[str] = None
