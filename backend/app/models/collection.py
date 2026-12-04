# I modelli separano le modifiche chieste dall'utente, i metadati proposti e lo stato
# restituito dalla raccolta.
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Name = Annotated[str, Field(min_length=1, max_length=200)]
Keywords = Annotated[
    list[Annotated[str, Field(min_length=1, max_length=100)]], Field(max_length=30)
]
JobStatus = Literal["pending", "processing", "ready", "failed", "idle"]


class CollectionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Name | None = None
    description: str | None = Field(default=None, max_length=4000)
    keywords: Keywords = Field(default_factory=list)


class CollectionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Name | None = None
    description: str | None = Field(default=None, max_length=4000)
    keywords: Keywords | None = None

    @model_validator(mode="after")
    def reject_null_required_fields(self):
        # Un campo assente lascia il valore intatto. Un null esplicito è ammesso solo
        # per la descrizione.
        for field in ("name", "keywords"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class CollectionMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Name
    description: str = Field(min_length=1, max_length=4000)
    keywords: Keywords = Field(min_length=1)


class Collection(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    description: str | None
    keywords: list[str]
    name_source: Literal["automatic", "manual"]
    manual_fields: list[str]
    metadata_status: JobStatus
    metadata_error: str | None
    ontology_status: JobStatus
    ontology_error: str | None
    reindex_status: JobStatus
    reindex_error: str | None
    active_ontology_id: UUID | None
    created_at: datetime
    updated_at: datetime
    document_count: int = 0
