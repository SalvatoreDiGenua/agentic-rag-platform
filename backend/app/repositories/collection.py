from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database.collection import CollectionModel, CollectionOntologyModel
from ..database.document import DocumentModel, DocumentPageModel
from ..models.collection import Collection
from ..models.collection_routing import CollectionRoutingCandidate
from ..models.document import DocumentSummary
from ..models.ontology import OntologySchema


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

    def response(self, row: CollectionModel) -> Collection:
        count = self.session.scalar(
            select(func.count())
            .select_from(DocumentModel)
            .where(DocumentModel.collection_id == row.id)
        )
        return Collection.model_validate(row).model_copy(
            update={"document_count": count or 0}
        )

    def list(self) -> list[Collection]:
        rows = self.session.scalars(
            select(CollectionModel).order_by(
                CollectionModel.created_at.desc(), CollectionModel.id
            )
        ).all()
        return [self.response(row) for row in rows]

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

    def validate_evidence(self, collection_id: UUID, schema: OntologySchema) -> None:
        evidence = [
            e for item in [*schema.classes, *schema.relations] for e in item.evidence
        ]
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

    def samples(self, collection_id: UUID) -> list[dict[str, str]]:
        """Sample the collection's full chronology with a fair, bounded text budget."""
        self.get(collection_id)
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
            raise ValueError("Collection has insufficient extracted text.")
        positions = (
            [
                index * (document_count - 1) // (selected_count - 1)
                for index in range(selected_count)
            ]
            if selected_count > 1
            else [0]
        )
        document_query = (
            select(DocumentModel.id)
            .where(DocumentModel.collection_id == collection_id)
            .order_by(DocumentModel.uploaded_at, DocumentModel.id)
            .limit(1)
        )
        # At most 20 UUIDs are fetched; include both oldest and newest documents.
        documents = [
            self.session.scalar(document_query.offset(position))
            for position in positions
        ]
        samples = []
        document_budget = 36000 // selected_count
        for document_id in documents:
            if document_id is None:
                continue
            page_count = (
                self.session.scalar(
                    select(func.count())
                    .select_from(DocumentPageModel)
                    .where(DocumentPageModel.document_id == document_id)
                )
                or 0
            )
            if not page_count:
                continue
            offsets = sorted({0, page_count // 2, page_count - 1})
            page_budget = min(1500, document_budget // len(offsets))
            for offset in offsets:
                page = self.session.execute(
                    select(
                        DocumentPageModel.id,
                        func.substr(DocumentPageModel.text, 1, page_budget).label(
                            "text"
                        ),
                    )
                    .where(DocumentPageModel.document_id == document_id)
                    .order_by(DocumentPageModel.page_number)
                    .offset(offset)
                    .limit(1)
                ).one_or_none()
                if page is not None and page.text.strip():
                    samples.append(
                        {
                            "document_id": str(document_id),
                            "page_id": str(page.id),
                            "text": page.text,
                        }
                    )
        if sum(len(sample["text"].strip()) for sample in samples) < 40:
            raise ValueError("Collection has insufficient extracted text.")
        return samples
