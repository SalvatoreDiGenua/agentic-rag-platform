# Lo stato del job indica il ciclo di vita, mentre la fase indica la parte della
# pipeline in esecuzione.
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class IngestionJob(BaseModel):
    id: UUID
    filename: str
    collection_id: UUID | None
    document_id: UUID | None
    status: Literal["pending", "processing", "ready", "failed", "cancelled"]
    stage: Literal[
        "queued", "extracting", "chunking", "embedding", "persisting", "complete"
    ]
    completed_units: int = Field(ge=0)
    total_units: int | None
    attempts: int
    revision: UUID
    error_code: str | None
    error: str | None
    retryable: bool
    cancellable: bool
    created_at: datetime
    updated_at: datetime


class IngestionAcceptedItem(BaseModel):
    filename: str
    job: IngestionJob | None = None
    error_code: str | None = None
    error: str | None = None


class IngestionBatchResult(BaseModel):
    items: list[IngestionAcceptedItem]
