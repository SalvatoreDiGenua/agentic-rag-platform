# La risposta della chat include i passaggi consultati e, su richiesta, una
# visualizzazione degli embedding.
from pydantic import BaseModel
from typing import Optional
from ..models.document import DocumentRetrievedChunks


class ChatResponse(BaseModel):
    query: str
    answer: str
    resources: DocumentRetrievedChunks
    visualization: Optional[str] = None
