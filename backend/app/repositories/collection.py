from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime
from unicodedata import normalize
from uuid import UUID, uuid4

from sqlalchemy import Integer, and_, case, func, or_, select, type_coerce
from sqlalchemy.orm import Session

from ..database.collection import (
    CollectionJobModel,
    CollectionModel,
    CollectionOntologyModel,
)
from ..database.document import DocumentModel, DocumentPageModel
from ..models.collection import Collection
from ..models.collection_routing import CollectionRoutingCandidate
from ..models.document import DocumentSummary
from ..models.ontology import OntologySchema

BASE_SAMPLE_POLICY = "even_20_documents_first_middle_last_pages_fair_36000_chars"
DIVERSE_SAMPLE_POLICY = "even_20_documents_jaccard_diverse_pages_fair_36000_chars"


def _spread(count: int, limit: int) -> list[int]:
    size = min(count, limit)
    if size < 2:
        return list(range(size))
    return [index * (count - 1) // (size - 1) for index in range(size)]


def _diverse_prefixes(prefixes: list[tuple[UUID, str]]) -> list[tuple[UUID, str]]:
    # Prefixes arrive in page order, so min() resolves ties by page number.
    candidates = []
    for page_id, text in prefixes:
        tokens = set(re.findall(r"[^\W_]+", normalize("NFKC", text).casefold()))
        if tokens:
            candidates.append((page_id, text, tokens))
    if not candidates:
        return []
    chosen = [candidates.pop(0)]
    while candidates and len(chosen) < 3:
        next_index = min(
            range(len(candidates)),
            key=lambda index: max(
                len(candidates[index][2] & tokens) / len(candidates[index][2] | tokens)
                for _, _, tokens in chosen
            ),
        )
        chosen.append(candidates.pop(next_index))
    return [(page_id, text) for page_id, text, _ in chosen]


class RoutingCatalogTooLarge(ValueError):
    pass


class CollectionRepository:
    def __init__(self, session: Session):
        self.session = session

    def contains_documents(self, collection_id: UUID | None) -> bool:
        return (
            self.session.scalar(
                select(DocumentModel.id)
                .where(DocumentModel.collection_id == collection_id)
                .limit(1)
            )
            is not None
        )

    # Il classificatore riceve solo collezioni con documenti e, se presente, il gruppo
    # dei documenti indipendenti.
    def routing_candidates(self) -> list[CollectionRoutingCandidate]:
        rows = self.session.execute(
            select(
                CollectionModel.id,
                CollectionModel.name,
                CollectionModel.description,
                CollectionModel.keywords,
                func.count(DocumentModel.id).label("document_count"),
            )
            .join(DocumentModel, DocumentModel.collection_id == CollectionModel.id)
            .group_by(CollectionModel.id)
            .order_by(CollectionModel.id)
            .limit(101)
        ).all()
        if len(rows) > 100:
            raise RoutingCatalogTooLarge(
                "Select a collection manually for a catalog larger than 100 collections"
            )
        candidates = [
            CollectionRoutingCandidate(
                collection_id=row.id,
                name=row.name[:200],
                description=row.description[:600] if row.description else None,
                keywords=row.keywords[:10],
                document_count=row.document_count,
            )
            for row in rows
        ]
        independent_count = (
            self.session.scalar(
                select(func.count())
                .select_from(DocumentModel)
                .where(DocumentModel.collection_id.is_(None))
            )
            or 0
        )
        if independent_count:
            names = self.session.scalars(
                select(DocumentModel.name)
                .where(DocumentModel.collection_id.is_(None))
                .order_by(DocumentModel.id)
                .limit(5)
            ).all()
            candidates.append(
                CollectionRoutingCandidate(
                    collection_id=None,
                    name="Documenti indipendenti",
                    description="Topic not classified. Available filenames: "
                    + ", ".join(name[:200] for name in names),
                    document_count=independent_count,
                )
            )
        return candidates

    def get(self, collection_id: UUID, *, lock: bool = False) -> CollectionModel:
        query = select(CollectionModel).where(CollectionModel.id == collection_id)
        if lock:
            query = query.with_for_update()
        row = self.session.scalar(query)
        if row is None:
            raise LookupError("Collection not found.")
        return row

    def locked_job(self, collection_id: UUID, kind: str) -> CollectionJobModel | None:
        return self.session.scalar(
            select(CollectionJobModel)
            .where(
                CollectionJobModel.collection_id == collection_id,
                CollectionJobModel.kind == kind,
            )
            .with_for_update()
        )

    def stage_job(self, collection: CollectionModel, kind: str) -> None:
        """Replace a queued revision in the caller's locked collection transaction."""
        job = self.locked_job(collection.id, kind)
        if job is None:
            job = CollectionJobModel(collection_id=collection.id, kind=kind)
            self.session.add(job)
        job.revision = uuid4()
        job.status = "pending"
        job.lease_token = None
        job.lease_until = None
        job.available_at = datetime.now(UTC)
        job.attempts = 0
        job.error = None
        setattr(collection, f"{kind}_status", "pending")
        setattr(collection, f"{kind}_error", None)

    def stage_metadata(
        self, collection: CollectionModel, *, explicit: bool = False
    ) -> None:
        if explicit or set(collection.manual_fields) != {
            "name",
            "description",
            "keywords",
        }:
            self.stage_job(collection, "metadata")

    def stage_upload(self, collection_id: UUID, *, auto_graph_index: bool) -> None:
        """Stage upload work in the caller's document transaction; never commit."""
        # Acquire the collection lock before any pending document rows flush.
        # Approval, deletion and other upload enqueues use the same lock order.
        with self.session.no_autoflush:
            collection = self.get(collection_id, lock=True)
            self.stage_metadata(collection)
            if auto_graph_index:
                self.stage_job(collection, "reindex")

    def response(
        self, row: CollectionModel, *, document_count: int | None = None
    ) -> Collection:
        if document_count is None:
            document_count = self.session.scalar(
                select(func.count())
                .select_from(DocumentModel)
                .where(DocumentModel.collection_id == row.id)
            )
        return Collection.model_validate(row).model_copy(
            update={"document_count": document_count or 0}
        )

    def list(self) -> list[Collection]:
        rows = self.session.execute(
            select(CollectionModel, func.count(DocumentModel.collection_id))
            .outerjoin(DocumentModel, DocumentModel.collection_id == CollectionModel.id)
            .group_by(CollectionModel.id)
            .order_by(CollectionModel.created_at.desc(), CollectionModel.id)
        )
        return [self.response(row, document_count=count) for row, count in rows]

    def documents(self, collection_id: UUID) -> list[DocumentSummary]:
        self.get(collection_id)
        query = (
            select(
                DocumentModel.id,
                DocumentModel.name,
                DocumentModel.uploaded_at,
                DocumentModel.collection_id,
                func.count(DocumentPageModel.id).label("page_count"),
            )
            .outerjoin(DocumentPageModel)
            .where(DocumentModel.collection_id == collection_id)
            .group_by(DocumentModel.id)
            .order_by(DocumentModel.uploaded_at.desc())
        )
        return [DocumentSummary(**row._mapping) for row in self.session.execute(query)]

    def ontology(
        self, collection_id: UUID, ontology_id: UUID
    ) -> CollectionOntologyModel:
        row = self.session.scalar(
            select(CollectionOntologyModel).where(
                CollectionOntologyModel.id == ontology_id,
                CollectionOntologyModel.collection_id == collection_id,
            )
        )
        if row is None:
            raise LookupError("Ontology not found.")
        return row

    # Le citazioni a sostegno dell'ontologia devono comparire nelle pagine della stessa
    # collezione.
    def validate_evidence(
        self, collection_id: UUID, schema: OntologySchema, *, required: bool = False
    ) -> None:
        items = [*schema.classes, *schema.relations]
        if required and any(not item.evidence for item in items):
            raise ValueError(
                "Each ontology class and relation must include at least one evidence quote."
            )
        evidence = [e for item in items for e in item.evidence]
        if not evidence:
            return
        pages = {
            row.id: row
            for row in self.session.execute(
                select(
                    DocumentPageModel.id,
                    DocumentPageModel.document_id,
                    DocumentPageModel.text,
                )
                .join(DocumentModel)
                .where(
                    DocumentModel.collection_id == collection_id,
                    DocumentPageModel.id.in_({e.page_id for e in evidence}),
                )
            )
        }
        for item in evidence:
            page = pages.get(item.page_id)
            if (
                page is None
                or page.document_id != item.document_id
                or item.quote not in page.text
            ):
                raise ValueError(
                    "Ontology evidence must quote a page in this collection verbatim."
                )

    def samples(
        self, collection_id: UUID, *, diversify: bool = False
    ) -> list[dict[str, str]]:
        """Sample the collection's full chronology with a fair, bounded text budget."""
        document_count = (
            self.session.scalar(
                select(func.count())
                .select_from(DocumentModel)
                .where(DocumentModel.collection_id == collection_id)
            )
            or 0
        )
        selected_count = min(20, document_count)
        if not selected_count:
            # A matching document already proves existence via its foreign key.
            self.get(collection_id)
            raise ValueError("Collection has insufficient extracted text.")
        ranked_documents = (
            select(
                DocumentModel.id,
                func.row_number()
                .over(order_by=(DocumentModel.uploaded_at, DocumentModel.id))
                .label("position"),
            )
            .where(DocumentModel.collection_id == collection_id)
            .subquery()
        )
        # At most 20 UUIDs are fetched; include both oldest and newest documents.
        documents = self.session.scalars(
            select(ranked_documents.c.id)
            .where(
                ranked_documents.c.position.in_(
                    [i + 1 for i in _spread(document_count, 20)]
                )
            )
            .order_by(ranked_documents.c.position)
        ).all()
        # Dividere il budget fra i documenti selezionati limita il peso dei documenti
        # più lunghi.
        document_budget = 36000 // selected_count
        samples = (
            self._diversified_samples(collection_id, documents, document_budget)
            if diversify
            else self._first_middle_last_samples(documents, document_budget)
        )
        if sum(len(sample["text"].strip()) for sample in samples) < 40:
            raise ValueError("Collection has insufficient extracted text.")
        return samples

    def _first_middle_last_samples(
        self, documents: list[UUID], document_budget: int
    ) -> list[dict[str, str]]:
        page = DocumentPageModel
        ranked = (
            select(
                page.id,
                page.document_id,
                func.count().over(partition_by=page.document_id).label("size"),
                func.row_number()
                .over(partition_by=page.document_id, order_by=page.page_number)
                .label("position"),
            )
            .where(page.document_id.in_(documents))
            .subquery()
        )
        size = type_coerce(ranked.c.size, Integer)
        # A two-page document has two distinct positions, since middle and last coincide.
        page_budget = case(
            (size == 1, min(1500, document_budget)),
            (size == 2, min(1500, document_budget // 2)),
            else_=min(1500, document_budget // 3),
        )
        excerpts = defaultdict(list)
        for row in self.session.execute(
            select(
                ranked.c.document_id,
                page.id,
                func.substr(page.text, 1, page_budget).label("text"),
            )
            .join(ranked, ranked.c.id == page.id)
            .where(ranked.c.position.in_((1, size // 2 + 1, size)))
            .order_by(ranked.c.document_id, ranked.c.position)
        ):
            if row.text.strip():
                excerpts[row.document_id].append(
                    {
                        "document_id": str(row.document_id),
                        "page_id": str(row.id),
                        "text": row.text,
                    }
                )
        return [sample for document in documents for sample in excerpts[document]]

    def _diversified_samples(
        self, collection_id: UUID, documents: list[UUID], document_budget: int
    ) -> list[dict[str, str]]:
        page = DocumentPageModel
        scope = (
            DocumentModel.collection_id == collection_id,
            page.document_id.in_(documents),
        )
        counts = self.session.execute(
            select(page.document_id, func.count().label("size"))
            .join(DocumentModel)
            .where(*scope)
            .group_by(page.document_id)
        ).all()
        if not counts:
            return []
        ranked = (
            select(
                page.id,
                page.document_id,
                func.row_number()
                .over(partition_by=page.document_id, order_by=page.page_number)
                .label("position"),
            )
            .join(DocumentModel)
            .where(*scope)
            .subquery()
        )
        positions = [
            and_(
                ranked.c.document_id == row.document_id,
                ranked.c.position.in_([index + 1 for index in _spread(row.size, 12)]),
            )
            for row in counts
        ]
        page_budget = min(1500, document_budget // 3)
        prefixes = defaultdict(list)
        for row in self.session.execute(
            select(
                ranked.c.document_id,
                page.id,
                func.substr(page.text, 1, page_budget).label("text"),
            )
            .join(ranked, ranked.c.id == page.id)
            .where(or_(*positions))
            .order_by(ranked.c.document_id, ranked.c.position)
        ):
            prefixes[row.document_id].append((row.id, row.text))

        return [
            {"document_id": str(document_id), "page_id": str(page_id), "text": text}
            for document_id in documents
            for page_id, text in _diverse_prefixes(prefixes[document_id])
        ]
