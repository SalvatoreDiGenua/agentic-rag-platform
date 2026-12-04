# Le prove attese identificano il PDF e la pagina fisica, così la stessa annotazione
# misura anche indici costruiti con parser o chunker diversi.

"""Run a scoped, document-anchored RAG retrieval comparison."""

import argparse
import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from math import log2
from pathlib import Path
from random import Random
from statistics import mean
from time import perf_counter
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.document import DocumentModel, DocumentPageModel
from app.models.document import DocumentRetrievedChunk
from app.models.retrieval import RetrievalMode
from app.models.types import NonEmptyString
from benchmarks.dataset import Dataset
from benchmarks.reporting import git_revision, nearest_rank

type Split = Literal["dev", "test"]
type Category = Literal["lookup", "exact_id", "layout", "multi_doc", "abstention"]
type Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
type EvidenceUnit = Annotated[tuple["GoldEvidence", ...], Field(min_length=1)]
type PageCatalog = Mapping[UUID, tuple[UUID, int, str]]

CATEGORIES = ("lookup", "exact_id", "layout", "multi_doc", "abstention")
POLICIES = {
    "current": (False, False),
    "lexical": (True, False),
    "rerank": (False, True),
    "both": (True, True),
}


class GoldRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GoldEvidence(GoldRecord):
    document_sha256: Digest
    page_number: Annotated[int, Field(ge=1)]
    quote: NonEmptyString


class GoldDocument(GoldRecord):
    sha256: Digest
    family: NonEmptyString
    source: Path


class GoldHistoryTurn(GoldRecord):
    user: NonEmptyString
    assistant: NonEmptyString


class GoldQuestion(GoldRecord):
    id: NonEmptyString
    query: NonEmptyString
    split: Split
    language: Literal["it", "en"]
    category: Category
    document_families: Annotated[tuple[NonEmptyString, ...], Field(min_length=1)]
    answerable: bool
    reference_answer: str
    required_phrases: tuple[NonEmptyString, ...]
    evidence: tuple[EvidenceUnit, ...]
    prior_turns: tuple[GoldHistoryTurn, ...] = ()

    @model_validator(mode="after")
    def validate_answer(self) -> Self:
        if self.answerable != (self.category != "abstention"):
            raise ValueError("Answerability must match the question category.")
        if self.answerable:
            if not (
                self.reference_answer.strip()
                and self.required_phrases
                and self.evidence
            ):
                raise ValueError(
                    "Answerable cases require a reference answer, phrases and evidence."
                )
        elif self.evidence or self.required_phrases:
            raise ValueError(
                "Abstention cases cannot contain positive evidence or phrases."
            )
        return self


class GoldSet(GoldRecord):
    schema_version: Literal[1]
    profile: Literal["smoke", "qualification"]
    documents: Annotated[tuple[GoldDocument, ...], Field(min_length=1)]
    questions: Annotated[tuple[GoldQuestion, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def validate_manifest(self) -> Self:
        family_by_hash = {doc.sha256: doc.family for doc in self.documents}
        if len(family_by_hash) != len(self.documents):
            raise ValueError("Document SHA-256 values must be unique.")
        if len({question.id for question in self.questions}) != len(self.questions):
            raise ValueError("Question IDs must be unique.")

        known_families = set(family_by_hash.values())
        family_splits: dict[str, Split] = {}
        for question in self.questions:
            families = set(question.document_families)
            if not families <= known_families:
                raise ValueError(f"{question.id} refers to an unknown document family.")
            if (
                question.category == "multi_doc"
                and len(
                    {
                        anchor.document_sha256
                        for unit in question.evidence
                        for anchor in unit
                    }
                )
                < 2
            ):
                raise ValueError(
                    f"{question.id} requires evidence from multiple documents."
                )
            for family in families:
                if family_splits.setdefault(family, question.split) != question.split:
                    raise ValueError(
                        f"Document family {family!r} occurs in both splits."
                    )
            for unit in question.evidence:
                for evidence in unit:
                    if family_by_hash.get(evidence.document_sha256) not in families:
                        raise ValueError(
                            f"{question.id} has evidence outside its declared families."
                        )

        if self.profile == "qualification":
            counts = Counter((q.split, q.category, q.language) for q in self.questions)
            for split in ("dev", "test"):
                for category in CATEGORIES:
                    it, en = (counts[split, category, lang] for lang in ("it", "en"))
                    if min(it, en) < 4 or it + en < 10:
                        raise ValueError(
                            f"Qualification requires 10 {split}/{category} questions, "
                            "including at least four per language."
                        )
        return self

    def selected_documents(
        self, split: Split | None = None
    ) -> tuple[GoldDocument, ...]:
        if split is None:
            return self.documents
        families = {
            family
            for q in self.questions
            if q.split == split
            for family in q.document_families
        }
        if not families:
            raise ValueError(f"No questions in split {split!r}.")
        return tuple(doc for doc in self.documents if doc.family in families)


@dataclass(frozen=True)
class EvidenceScores:
    recall: float | None
    ndcg: float | None
    all_evidence_found: bool | None


@dataclass(frozen=True)
class CorpusDocument:
    name: str
    sha256: str
    embedding_model: str | None


def load_gold(path: Path) -> GoldSet:
    return GoldSet.model_validate_json(path.read_bytes())


def verify_local_sources(
    gold: GoldSet, manifest_path: Path, *, split: Split | None = None
) -> dict[str, Path]:
    sources = {}
    for document in gold.selected_documents(split):
        source = (manifest_path.parent / document.source).resolve()
        if sha256(source.read_bytes()).hexdigest() != document.sha256:
            raise ValueError(f"PDF SHA-256 mismatch: {document.source.name}")
        sources[document.sha256] = source
    return sources


def _anchor_matches(candidate: GoldEvidence, expected: GoldEvidence) -> bool:
    return (
        candidate.document_sha256 == expected.document_sha256
        and candidate.page_number == expected.page_number
        and " ".join(expected.quote.split()) in " ".join(candidate.quote.split())
    )


def score_evidence(
    expected: Sequence[EvidenceUnit],
    ranked: Sequence[Sequence[GoldEvidence]],
    *,
    k: int,
) -> EvidenceScores:
    if k < 1:
        raise ValueError("k must be positive.")
    if not expected:
        return EvidenceScores(None, None, None)

    remaining = set(range(len(expected)))
    gain = 0.0
    for rank, candidates in enumerate(ranked[:k], start=1):
        matched = {
            unit
            for unit in remaining
            if any(
                _anchor_matches(candidate, anchor)
                for candidate in candidates
                for anchor in expected[unit]
            )
        }
        if matched:
            gain += 1 / log2(rank + 1)
            remaining.difference_update(matched)
    ideal = sum(1 / log2(rank + 1) for rank in range(1, min(k, len(expected)) + 1))
    return EvidenceScores(
        1 - len(remaining) / len(expected), gain / ideal, not remaining
    )


def verified_chunk_anchors(
    chunk: DocumentRetrievedChunk, hashes: Mapping[UUID, str], pages: PageCatalog
) -> tuple[GoldEvidence, ...]:
    document_hash = hashes.get(chunk.document_id)
    if document_hash is None:
        return ()
    anchors = []
    for span in chunk.source_spans:
        page = pages.get(span.page_id)
        if (
            page is not None
            and page[0] == chunk.document_id
            and page[1] == span.page_number
            and page[2][span.start_offset : span.end_offset] == span.text
        ):
            anchors.append(
                GoldEvidence(
                    document_sha256=document_hash, page_number=page[1], quote=span.text
                )
            )
    return tuple(anchors)


def collection_inventory(
    session: Session, collection_id: UUID
) -> dict[UUID, CorpusDocument]:
    rows = session.execute(
        select(
            DocumentModel.id,
            DocumentModel.name,
            DocumentModel.embedding_model,
            DocumentModel.content,
        )
        .where(DocumentModel.collection_id == collection_id)
        .execution_options(yield_per=1)
    )
    return {
        row.id: CorpusDocument(
            row.name, sha256(row.content).hexdigest(), row.embedding_model
        )
        for row in rows
    }


def _check_inventory(
    gold: GoldSet, split: Split, inventory: Mapping[UUID, CorpusDocument]
) -> None:
    expected = Counter(doc.sha256 for doc in gold.selected_documents(split))
    actual = Counter(doc.sha256 for doc in inventory.values())
    if expected != actual:
        raise ValueError(
            "The collection must contain exactly the manifest documents for the selected split."
        )


def export_graph_rag(
    gold: GoldSet, split: Split, inventory: Mapping[UUID, CorpusDocument]
) -> dict:
    _check_inventory(gold, split, inventory)
    names = {document.sha256: document.name for document in inventory.values()}
    if len(set(names.values())) != len(names):
        raise ValueError("GraphRAG export requires unique published document names.")
    categories = {
        "lookup": "factual",
        "layout": "factual",
        "exact_id": "rare_term",
        "multi_doc": "multi_document",
        "abstention": "insufficient_evidence",
    }
    return Dataset.model_validate(
        {
            "corpus": "real",
            "questions": [
                {
                    "id": q.id,
                    "category": categories[q.category],
                    "query": q.query,
                    "split": q.split,
                    "reference_answer": q.reference_answer,
                    "expected_abstention": not q.answerable,
                    "required_phrases": q.required_phrases,
                    "source_documents": [
                        names[doc.sha256]
                        for doc in gold.documents
                        if doc.family in q.document_families
                    ],
                    "evidence": [
                        {
                            "document": names[unit[0].document_sha256],
                            "page": unit[0].page_number,
                            "quote": unit[0].quote,
                        }
                        for unit in q.evidence
                    ],
                }
                for q in gold.questions
                if q.split == split
            ],
        }
    ).model_dump(mode="json")


def _summary(rows: list[dict]) -> dict:
    result = {
        "observations": len(rows),
        "p95_ms": nearest_rank(r["latency_ms"] for r in rows),
    }
    for key in ("recall", "ndcg", "all_evidence_found"):
        values = [row[key] for row in rows if row[key] is not None]
        result[key] = {"value": mean(values) if values else None, "n": len(values)}
    return result


def _family_groups(gold: GoldSet, split: Split) -> dict[str, tuple[str, ...]]:
    groups: list[set[str]] = []
    questions = [question for question in gold.questions if question.split == split]
    for question in questions:
        families = set(question.document_families)
        connected = [group for group in groups if group & families]
        for group in connected:
            families.update(group)
            groups.remove(group)
        groups.append(families)
    return {
        question.id: tuple(
            sorted(
                next(
                    group for group in groups if group & set(question.document_families)
                )
            )
        )
        for question in questions
    }


def paired_recall_interval(
    control: dict, candidate: dict, *, repetitions: int = 2_000
) -> dict:
    comparable = (
        "gold_sha256",
        "split",
        "top_k",
        "passes",
        "retrieval_mode",
        "profile",
    )
    if any(control[key] != candidate[key] for key in comparable):
        raise ValueError(
            "Both runs must use the same manifest, split, depth, mode and passes."
        )
    for key in (
        "candidate_k",
        "embedding_model",
        "reranker_model",
        "graph_verify_paths",
    ):
        if control.get(key) != candidate.get(key):
            raise ValueError(f"Paired runs must use the same {key}.")
    by_id = {(row["id"], row["pass"]): row for row in control["rows"]}
    if set(by_id) != {(row["id"], row["pass"]) for row in candidate["rows"]}:
        raise ValueError("The paired runs do not contain the same observations.")
    groups = defaultdict(list)
    for row in candidate["rows"]:
        baseline = by_id[row["id"], row["pass"]]
        if row["recall"] is not None:
            groups[tuple(row["family_group"])].append(
                row["recall"] - baseline["recall"]
            )
    batches = list(groups.values())
    if not batches:
        return {"observations": 0, "family_groups": 0, "difference": None, "ci95": None}
    generator = Random(42)
    distribution = [
        mean(
            value
            for batch in generator.choices(batches, k=len(batches))
            for value in batch
        )
        for _ in range(repetitions)
    ]
    return {
        "observations": sum(map(len, batches)),
        "family_groups": len(batches),
        "difference": mean(value for batch in batches for value in batch),
        "ci95": [nearest_rank(distribution, 0.025), nearest_rank(distribution, 0.975)],
    }


def run(
    gold: GoldSet,
    collection_id: UUID,
    *,
    split: Split,
    passes: int = 3,
    retrieval_mode: RetrievalMode = RetrievalMode.HYBRID,
    retrieval_policy: str = "current",
    top_k: int = 10,
) -> dict:
    from app.config import get_settings
    from app.database import initialize_db  # noqa: F401 - register related ORM models
    from app.database.collection import CollectionModel
    from app.database.connection import get_engine
    from app.dependencies.reranker import get_reranker_service
    from app.dependencies.retrieval import get_retrieval_service
    from app.repositories.document.postgres import PostgresDocumentRepository
    from app.services.embedding import get_embedding_service

    if passes < 1 or not 1 <= top_k <= 50:
        raise ValueError("Use positive passes and top-k between 1 and 50.")
    if retrieval_policy not in POLICIES or (
        retrieval_mode != RetrievalMode.HYBRID and retrieval_policy != "current"
    ):
        raise ValueError(
            "Experimental policies are available only in hybrid retrieval."
        )
    lexical, rerank_after_fusion = POLICIES[retrieval_policy]
    settings, engine = get_settings(), get_engine()
    with Session(engine) as session:
        collection = session.get(CollectionModel, collection_id)
        if collection is None:
            raise ValueError("The benchmark collection does not exist.")
        ontology_id = collection.active_ontology_id
        inventory = collection_inventory(session, collection_id)
        _check_inventory(gold, split, inventory)
        pages = {
            page.id: (page.document_id, page.page_number, page.text)
            for page in session.execute(
                select(
                    DocumentPageModel.id,
                    DocumentPageModel.document_id,
                    DocumentPageModel.page_number,
                    DocumentPageModel.text,
                )
                .join(DocumentModel)
                .where(DocumentModel.collection_id == collection_id)
            )
        }
    hashes = {key: doc.sha256 for key, doc in inventory.items()}

    groups = _family_groups(gold, split)
    rows = []
    questions = [question for question in gold.questions if question.split == split]
    for repetition in range(1, passes + 1):
        for question in questions:
            with Session(engine) as session:
                repository = PostgresDocumentRepository(
                    session,
                    collection_id=collection_id,
                    scoped=True,
                    embedding_model=settings.embedding_model,
                )
                service = get_retrieval_service(
                    repository,
                    engine,
                    settings,
                    get_embedding_service,
                    get_reranker_service,
                    collection_id,
                )
                started = perf_counter()
                outcome = service.retrieve_mode(
                    question.query,
                    retrieval_mode,
                    top_k=top_k,
                    rerank=True,
                    lexical=lexical,
                    rerank_after_fusion=rerank_after_fusion,
                    candidate_k=top_k
                    if retrieval_mode == RetrievalMode.HYBRID
                    else None,
                )
                latency_ms = (perf_counter() - started) * 1000
            if any(chunk.document_id not in hashes for chunk in outcome.chunks):
                raise RuntimeError(
                    "Retrieval returned a document outside the qualification collection."
                )
            anchors = [
                verified_chunk_anchors(chunk, hashes, pages) for chunk in outcome.chunks
            ]
            rows.append(
                {
                    "id": question.id,
                    "category": question.category,
                    "family_group": groups[question.id],
                    "pass": repetition,
                    "latency_ms": latency_ms,
                    "graph_status": outcome.graph_status,
                    "legacy_chunks": sum(
                        not chunk.source_spans for chunk in outcome.chunks
                    ),
                    "unanchored_chunks": sum(not matching for matching in anchors),
                    **asdict(score_evidence(question.evidence, anchors, k=top_k)),
                }
            )

    with Session(engine) as session:
        collection = session.get(CollectionModel, collection_id)
        if (
            collection is None
            or collection.active_ontology_id != ontology_id
            or collection_inventory(session, collection_id) != inventory
        ):
            raise RuntimeError(
                "The benchmark corpus or its ontology changed during measurement."
            )
    return {
        "profile": gold.profile,
        "split": split,
        "passes": passes,
        "top_k": top_k,
        "commit": git_revision(),
        "gold_sha256": sha256(gold.model_dump_json().encode()).hexdigest(),
        "collection_id": str(collection_id),
        "collection_size": len(inventory),
        "active_ontology_id": str(ontology_id) if ontology_id else None,
        "embedding_model": settings.embedding_model,
        "reranker_model": settings.reranker_model,
        "graph_extraction_model": settings.graph_extraction_model,
        "tokenizer_file_sha256": (
            sha256(Path(settings.chunking_tokenizer_path).read_bytes()).hexdigest()
            if settings.chunking_tokenizer_path
            else None
        ),
        "retrieval_mode": retrieval_mode.value,
        "retrieval_policy": retrieval_policy,
        "candidate_k": top_k if retrieval_mode == RetrievalMode.HYBRID else None,
        "graph_hops": settings.graph_retrieval_hops,
        "graph_max_bytes": settings.graph_retrieval_max_bytes,
        "graph_verify_paths": settings.graph_verify_paths,
        "graph_hybrid_allow_partial": getattr(
            settings, "graph_hybrid_allow_partial", False
        ),
        "rows": rows,
        "summary": _summary(rows),
        "by_category": {
            name: _summary([row for row in rows if row["category"] == name])
            for name in sorted({question.category for question in questions})
        },
    }


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", required=True, type=Path)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--collection-id", type=UUID)
    parser.add_argument("--split", choices=("dev", "test"), default="test")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--passes", type=int, default=3)
    parser.add_argument(
        "--retrieval-mode",
        type=RetrievalMode,
        choices=tuple(RetrievalMode),
        default=RetrievalMode.HYBRID,
    )
    parser.add_argument(
        "--retrieval-policy", choices=tuple(POLICIES), default="current"
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--compare-to", type=Path)
    parser.add_argument("--export-graph-rag", type=Path)
    parser.add_argument("--commit", help="Source revision when Git is unavailable.")
    args = parser.parse_args()
    gold = load_gold(args.gold)
    verify_local_sources(gold, args.gold)
    if args.validate_only:
        print(
            f"Validated {gold.profile} manifest: {len(gold.documents)} documents, {len(gold.questions)} questions."
        )
        return
    if not args.collection_id or not (args.output or args.export_graph_rag):
        parser.error("Provide --collection-id and --output or --export-graph-rag.")
    if args.compare_to and not args.output:
        parser.error("--compare-to requires --output.")
    if args.export_graph_rag:
        from app.database import (
            initialize_db,  # noqa: F401 - register related ORM models
        )
        from app.database.connection import get_engine

        with Session(get_engine()) as session:
            inventory = collection_inventory(session, args.collection_id)
        _write(args.export_graph_rag, export_graph_rag(gold, args.split, inventory))
    if args.output:
        report = run(
            gold,
            args.collection_id,
            split=args.split,
            passes=args.passes,
            top_k=args.top_k,
            retrieval_mode=args.retrieval_mode,
            retrieval_policy=args.retrieval_policy,
        )
        report["manifest_file_sha256"] = sha256(args.gold.read_bytes()).hexdigest()
        if args.commit:
            report["commit"] = args.commit
        if args.compare_to:
            report["paired_recall"] = paired_recall_interval(
                json.loads(args.compare_to.read_text(encoding="utf-8")), report
            )
        _write(args.output, report)


if __name__ == "__main__":
    main()
