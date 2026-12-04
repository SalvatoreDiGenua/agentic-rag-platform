# Il vocabolario della raccolta è validato prima della compilazione RDF, compresa la
# gerarchia tra le classi.
"""Validated domain vocabulary. RDF namespaces are chosen only by the server."""

from datetime import datetime
from graphlib import CycleError, TopologicalSorter
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

LocalName = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,79}$")]
Label = Annotated[str, Field(min_length=1, max_length=200)]
RESERVED_IDS = {
    value.casefold()
    for value in (
        "Entity",
        "Concept",
        "Document",
        "Page",
        "Chunk",
        "Relation",
        "Evidence",
        "ontology",
        "relatedTo",
        "partOf",
        "hasPart",
        "requires",
        "uses",
        "hasException",
        "hasConcept",
        "hasEvidence",
        "sourceDocument",
        "sourcePage",
        "sourceChunk",
        "hasPage",
        "hasChunk",
        "pageNumber",
        "quote",
        "startOffset",
        "endOffset",
    )
}


class OntologyEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    document_id: UUID
    page_id: UUID
    quote: str = Field(min_length=1, max_length=2000)


class OntologyClass(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: LocalName
    label: Label
    description: str = Field(default="", max_length=2000)
    parent_id: LocalName | None = None
    synonyms: list[Label] = Field(default_factory=list, max_length=30)
    evidence: list[OntologyEvidence] = Field(default_factory=list, max_length=20)


class OntologyRelation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: LocalName
    label: Label
    description: str = Field(default="", max_length=2000)
    domain: LocalName
    range: LocalName
    synonyms: list[Label] = Field(default_factory=list, max_length=30)
    evidence: list[OntologyEvidence] = Field(default_factory=list, max_length=20)


class OntologySchema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    domain_name: Label
    domain_description: str = Field(default="", max_length=4000)
    classes: list[OntologyClass] = Field(min_length=1, max_length=100)
    relations: list[OntologyRelation] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def validate_vocabulary(self) -> Self:
        identifiers = [item.id.casefold() for item in [*self.classes, *self.relations]]
        if set(identifiers) & RESERVED_IDS:
            raise ValueError(
                "Identifiers must not shadow the base ontology vocabulary."
            )
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Class and relation identifiers must be unique.")
        for items in (self.classes, self.relations):
            labels = [item.label.casefold() for item in items]
            if len(labels) != len(set(labels)):
                raise ValueError("Class/relation labels must be unique.")
        parents = {item.id: item.parent_id for item in self.classes}
        if any(
            parent is not None and parent not in parents for parent in parents.values()
        ):
            raise ValueError("Unknown parent class.")
        # La gerarchia RDF richiede che la catena delle classi padre sia priva di cicli.
        dependencies = {
            kind: [parent] if parent else [] for kind, parent in parents.items()
        }
        try:
            TopologicalSorter(dependencies).prepare()
        except CycleError:
            raise ValueError("Class hierarchy must be acyclic.") from None
        for relation in self.relations:
            if relation.domain not in parents or relation.range not in parents:
                raise ValueError(
                    "Relation domain/range must reference a declared class."
                )
        return self


class OntologyProposal(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    collection_id: UUID
    version: int
    status: Literal["draft", "approved", "superseded", "rejected", "failed"]
    schema_definition: OntologySchema = Field(alias="schema_json")
    turtle: str
    created_at: datetime
    updated_at: datetime
