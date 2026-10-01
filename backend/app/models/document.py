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


type DocumentPages = list[DocumentPage]


class DocumentChunk(BaseModel):
    document_name: str
    page_number: int
    chunk_index: int
    text: str


type DocumentChunks = list[DocumentChunk]


class DocumentChunkEmbedding(BaseModel):
    embedding: list[float]
    chunk: DocumentChunk


type DocumentChunksEmbedding = list[DocumentChunkEmbedding]


class DocumentUploadResult(BaseModel):
    status: str
    document_name: str


class DocumentRetrievedChunk(BaseModel):
    document_name: str
    page_number: int
    chunk_index: int
    text: str
    score: float


type DocumentRetrievedChunks = list[DocumentRetrievedChunk]


class DocumentVector(BaseModel):
    document_name: str
    page_number: int
    chunk_index: int
    vector: list[float]


type DocumentVectors = list[DocumentVector]
