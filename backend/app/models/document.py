from pydantic import BaseModel
from datetime import datetime


class Document(BaseModel):
    name: str
    content: bytes
    uploaded_at: datetime


class DocumentPage(BaseModel):
    document_name: str
    page_number: int
    text: str
