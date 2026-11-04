from uuid import UUID, uuid4
from pydantic import BaseModel, Field
from datetime import datetime
from .types import NonEmptyString


class Document(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    name: NonEmptyString
    content: bytes
    uploaded_at: datetime | None


class DocumentPage(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    document_id: UUID
    page_number: int
    text: NonEmptyString


type DocumentPages = list[DocumentPage]


class DocumentChunk(BaseModel):
    id: UUID | None
    page_id: UUID
    chunk_index: int
    text: NonEmptyString
    embedding: list[float]


type DocumentChunks = list[DocumentChunk]


class DocumentUploadResult(BaseModel):
    status: str
    document_id: UUID
    document_name: str
    uploaded_at: datetime


class DocumentBulkUploadResult(BaseModel):
    filename: str
    document: DocumentUploadResult | None = None
    error: str | None = None


class DocumentGetResponse(BaseModel):
    id: UUID
    filename: NonEmptyString
    uploaded_at: datetime | None


class DocumentRetrievedChunk(BaseModel):
    document_id: UUID
    document_name: str
    page_id: UUID
    chunk_id: UUID
    text: str
    score: float
    page_number: int | None = None


type DocumentRetrievedChunks = list[DocumentRetrievedChunk]


class DocumentVector(BaseModel):
    document_id: UUID | None
    document_name: str
    page_number: int
    chunk_index: int
    vector: list[float]


type DocumentVectors = list[DocumentVector]


class DocumentSummary(BaseModel):
    id: UUID
    name: NonEmptyString
    uploaded_at: datetime | None
    page_count: int


type DocumentSummaries = list[DocumentSummary]


class DocumentPageDetails(BaseModel):
    document_id: UUID
    document_name: str
    page_id: UUID
    page_number: int
    text: str
