# Documenti, pagine e chunk hanno identificatori distinti per risalire dal passaggio
# recuperato alla pagina originale.
from datetime import datetime
from typing import Self
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, model_validator

from .types import NonEmptyString


class Document(BaseModel):
    collection_id: UUID | None = None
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


class DocumentSourceSpan(BaseModel):
    page_id: UUID
    page_number: int = Field(ge=1)
    start_offset: int = Field(ge=0)
    end_offset: int = Field(gt=0)
    text: str = Field(min_length=1)

    # Il testo citato deve avere la stessa lunghezza dell'intervallo nella pagina.
    @model_validator(mode="after")
    def validate_offsets(self) -> Self:
        if self.end_offset - self.start_offset != len(self.text):
            raise ValueError(
                "Source offsets must match the length of the page excerpt."
            )
        return self

    def matches_page(self, page: DocumentPage) -> bool:
        return (
            self.page_id == page.id
            and self.page_number == page.page_number
            and 0 <= self.start_offset < self.end_offset <= len(page.text)
            and self.text == page.text[self.start_offset : self.end_offset]
        )


class DocumentChunk(BaseModel):
    id: UUID | None
    page_id: UUID
    chunk_index: int
    text: NonEmptyString
    embedding_text: str | None = None
    embedding: list[float] | None
    parent_id: UUID | None = None
    source_spans: list[DocumentSourceSpan] = Field(default_factory=list)


type DocumentChunks = list[DocumentChunk]


def leaf_chunks(chunks: DocumentChunks) -> DocumentChunks:
    parents = {chunk.parent_id for chunk in chunks if chunk.parent_id is not None}
    return [chunk for chunk in chunks if chunk.id not in parents]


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
    collection_id: UUID | None = None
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
    parent_id: UUID | None = None
    source_spans: list[DocumentSourceSpan] = Field(default_factory=list)


type DocumentRetrievedChunks = list[DocumentRetrievedChunk]


class DocumentVector(BaseModel):
    document_id: UUID | None
    document_name: str
    page_number: int
    chunk_index: int
    vector: list[float]
    chunk_id: UUID | None = None


type DocumentVectors = list[DocumentVector]


class DocumentSummary(BaseModel):
    collection_id: UUID | None = None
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
