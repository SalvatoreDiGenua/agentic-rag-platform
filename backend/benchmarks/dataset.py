# I driver HTTP e in-process usano lo stesso contratto per domande e citazioni.
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class Reference(BaseModel):
    document: str
    page: int = Field(ge=1)
    quote: str | None = None
    document_id: UUID | None = None


class Question(BaseModel):
    id: str
    category: Literal[
        "factual",
        "multi_document",
        "multi_hop",
        "relation",
        "condition_exception",
        "insufficient_evidence",
        "rare_term",
        "synonym",
        "acronym",
        "definition",
        "follow_up",
    ]
    query: str
    reference_answer: str
    required_phrases: list[str] = Field(default_factory=list)
    evidence: list[Reference]
    graph_path: list[str] = Field(default_factory=list)
    family_id: str | None = None
    split: Literal["dev", "test"] = "dev"
    expected_abstention: bool = False
    prior_user_turns: list[str] = Field(default_factory=list)
    source_documents: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_answer_gold(self) -> Self:
        if not self.expected_abstention and not self.required_phrases:
            raise ValueError("An answerable case must specify required phrases.")
        return self

    @property
    def annotated_documents(self) -> set[str]:
        return {
            *self.source_documents,
            *(reference.document for reference in self.evidence),
        }

    @property
    def primary_group(self) -> str | None:
        if self.category in {"rare_term", "acronym"}:
            return "identifiers"
        if self.category in {
            "synonym",
            "multi_hop",
            "insufficient_evidence",
            "follow_up",
        }:
            return self.category
        return None


class Dataset(BaseModel):
    corpus: Literal["synthetic", "real"]
    documents: dict[str, list[str]] = Field(default_factory=dict)
    questions: list[Question] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_splits(self) -> Self:
        splits = {}
        question_ids = set()
        for question in self.questions:
            if question.id in question_ids:
                raise ValueError(f"Duplicate question ID {question.id!r}.")
            question_ids.add(question.id)
            family = question.family_id or question.id
            groups = [("family", family)] + [
                ("source document", document)
                for document in question.annotated_documents
            ]
            for kind, identifier in groups:
                if (
                    splits.setdefault((kind, identifier), question.split)
                    != question.split
                ):
                    raise ValueError(
                        f"Question {kind} {identifier!r} spans dev and test."
                    )
        return self
