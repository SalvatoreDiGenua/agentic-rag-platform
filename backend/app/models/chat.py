from pydantic import BaseModel
from ..models.document import DocumentRetrievedChunk


class ChatResponse(BaseModel):
    query: str
    answer: str
    resources: list[DocumentRetrievedChunk]
