from uuid import UUID
from pydantic import BaseModel
from datetime import datetime
from .types import NonEmptyString


class Document(BaseModel):
    id: UUID | None
    name: NonEmptyString
    content: bytes
    uploaded_at: datetime


class DocumentPage(BaseModel):
    id: UUID | None
    document_id: UUID | None
    page_number: int
    text: NonEmptyString


type DocumentPages = list[DocumentPage]


class DocumentChunk(BaseModel):
    id: UUID | None
    page_id: UUID | None
    chunk_index: int
    text: NonEmptyString
    embedding: list[float]


type DocumentChunks = list[DocumentChunk]


class DocumentChunkEmbedding(BaseModel):
    embedding: list[float]
    chunk: DocumentChunk


type DocumentChunksEmbedding = list[DocumentChunkEmbedding]


class DocumentUploadResult(BaseModel):
    status: str
    document_id: UUID | None
    document_name: str


class DocumentRetrievedChunk(BaseModel):
    document_id: UUID | None
    document_name: str
    page_number: int
    chunk_index: int
    text: str
    score: float


type DocumentRetrievedChunks = list[DocumentRetrievedChunk]


class DocumentVector(BaseModel):
    document_id: UUID | None
    document_name: str
    page_number: int
    chunk_index: int
    vector: list[float]


type DocumentVectors = list[DocumentVector]
