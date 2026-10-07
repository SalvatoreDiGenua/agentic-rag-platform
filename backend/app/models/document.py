from uuid import UUID, uuid4
from pydantic import BaseModel, Field
from datetime import datetime
from .types import NonEmptyString


class Document(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    name: NonEmptyString
    content: bytes
    uploaded_at: datetime


class DocumentPage(BaseModel):
    document_id: UUID
    document_name: NonEmptyString
    page_number: int
    text: NonEmptyString


type DocumentPages = list[DocumentPage]


class DocumentChunk(BaseModel):
    document_id: UUID
    document_name: NonEmptyString
    page_number: int
    chunk_index: int
    text: NonEmptyString


type DocumentChunks = list[DocumentChunk]


class DocumentChunkEmbedding(BaseModel):
    embedding: list[float]
    chunk: DocumentChunk


type DocumentChunksEmbedding = list[DocumentChunkEmbedding]


class DocumentUploadResult(BaseModel):
    status: str
    document_id: UUID
    document_name: str


class DocumentRetrievedChunk(BaseModel):
    document_id: UUID
    document_name: str
    page_number: int
    chunk_index: int
    text: str
    score: float


type DocumentRetrievedChunks = list[DocumentRetrievedChunk]


class DocumentVector(BaseModel):
    document_id: UUID
    document_name: str
    page_number: int
    chunk_index: int
    vector: list[float]


type DocumentVectors = list[DocumentVector]
