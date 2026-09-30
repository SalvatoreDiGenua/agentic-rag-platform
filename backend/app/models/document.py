from pydantic import BaseModel
from datetime import datetime


class Document(BaseModel):
    name: str
    content: bytes
    uploaded_at: datetime
