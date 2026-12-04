"""All ingestion transactions are short and own their session.

The workspace advisory lock serializes admission and global claim capacity. Final
publication locks collection -> ingestion job -> document/collection work.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import Engine, and_, func, or_, select, text, update
from sqlalchemy.orm import Session, defer

from ..database.collection import CollectionModel
from ..database.ingestion import DocumentIngestionJob
from ..models.ingestion import IngestionJob

LEASE_SECONDS = 120
MAX_ATTEMPTS = 3
ADMISSION_LOCK = 719231247
ACTIVE = ("pending", "processing")
TERMINAL = ("ready", "failed", "cancelled")
UNSET = object()


class IngestionConflict(ValueError):
    pass


class IngestionCapacity(ValueError):
    pass


@dataclass(frozen=True)
class ClaimedIngestionJob:
    id: UUID
    revision: UUID
    lease_token: UUID
    filename: str
    collection_id: UUID | None
    source: bytes


class IngestionRepository:
    def __init__(
        self,
        engine: Engine,
        *,
        settings=None,
        clock: Callable[[], datetime] | None = None,
    ):
        self.engine = engine
        self.settings = settings
        self.clock = clock or (lambda: datetime.now(UTC))

    def _setting(self, name, default):
        return getattr(self.settings, name, default)

    # Il lock transazionale serializza le verifiche di capacità tra processi distinti.
    @staticmethod
    def _admission_lock(session):
        session.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": ADMISSION_LOCK}
        )

    def _dto(self, row) -> IngestionJob:
        return IngestionJob(
            **{
                field: getattr(row, field)
                for field in IngestionJob.model_fields
                if field not in ("retryable", "cancellable")
            },
            retryable=(
                row.status == "failed"
                and row.source_expires_at is not None
                and row.source_expires_at > self.clock()
            ),
            cancellable=row.status in (*ACTIVE, "failed"),
        )

    def _admit(self, session, *, extra_jobs=1, extra_bytes=0):
        active = session.scalar(
            select(func.count())
            .select_from(DocumentIngestionJob)
            .where(DocumentIngestionJob.status.in_(ACTIVE))
        )
        retained = session.scalar(
            select(
                func.coalesce(
                    func.sum(func.octet_length(DocumentIngestionJob.source)), 0
                )
            )
        )
        if active + extra_jobs > self._setting(
            "ingestion_max_active_jobs", 20
        ) or retained + extra_bytes > self._setting(
            "ingestion_max_retained_bytes", 209715200
        ):
            raise IngestionCapacity(
                "Ingestion capacity is full. Retry when active jobs finish or retained sources expire."
            )

    def enqueue(
        self,
        *,
        filename: str,
        content: bytes,
        idempotency_key: UUID,
        collection_id: UUID | None = None,
    ) -> IngestionJob:
        digest = sha256(content).hexdigest()
        with Session(self.engine) as session, session.begin():
            # Scope/FK lock precedes job locks, matching collection deletion.
            if (
                collection_id is not None
                and session.scalar(
                    select(CollectionModel.id)
                    .where(CollectionModel.id == collection_id)
                    .with_for_update()
                )
                is None
            ):
                raise LookupError("Collection not found.")
            self._admission_lock(session)
            existing = session.scalar(
                select(DocumentIngestionJob)
                .options(defer(DocumentIngestionJob.source))
                .where(DocumentIngestionJob.idempotency_key == idempotency_key)
            )
            # Un retry HTTP riusa il job se coincidono contenuto, nome e collezione.
            if existing is not None:
                if (
                    existing.content_sha256,
                    existing.filename,
                    existing.collection_id,
                ) != (digest, filename, collection_id):
                    raise IngestionConflict(
                        "The upload key already identifies a different file or collection."
                    )
                return self._dto(existing)
            self._admit(session, extra_bytes=len(content))
            now = self.clock()
            row = DocumentIngestionJob(
                filename=filename,
                source=content,
                idempotency_key=idempotency_key,
                content_sha256=digest,
                collection_id=collection_id,
                document_id=None,
                created_at=now,
                updated_at=now,
                available_at=now,
            )
            session.add(row)
            session.flush()
            return self._dto(row)

    def _get(
        self, session, job_id, *, collection_id=UNSET, lock=False, include_source=False
    ):
        query = select(DocumentIngestionJob).where(DocumentIngestionJob.id == job_id)
        if not include_source:
            query = query.options(defer(DocumentIngestionJob.source))
        if lock:
            query = query.with_for_update()
        row = session.scalar(query)
        if row is None:
            raise LookupError("Ingestion job not found.")
        if collection_id is not UNSET and row.collection_id != collection_id:
            raise IngestionConflict(
                "The job does not belong to the selected collection."
            )
        return row

    def get(self, job_id, *, collection_id=UNSET) -> IngestionJob:
        with Session(self.engine) as session:
            return self._dto(self._get(session, job_id, collection_id=collection_id))

    def list(self, collection_id=None) -> list[IngestionJob]:
        with Session(self.engine) as session:
            base = (
                select(DocumentIngestionJob)
                .options(defer(DocumentIngestionJob.source))
                .where(DocumentIngestionJob.collection_id == collection_id)
            )
            active = list(
                session.scalars(
                    base.where(DocumentIngestionJob.status.in_(ACTIVE))
                    .order_by(DocumentIngestionJob.created_at, DocumentIngestionJob.id)
                    .limit(50)
                )
            )
            terminal = list(
                session.scalars(
                    base.where(DocumentIngestionJob.status.in_(TERMINAL))
                    .order_by(
                        DocumentIngestionJob.created_at.desc(),
                        DocumentIngestionJob.id.desc(),
                    )
                    .limit(50 - len(active))
                )
            )
            return [self._dto(row) for row in (*active, *terminal)]

    def cancel(self, job_id, *, collection_id=UNSET) -> IngestionJob:
        with Session(self.engine) as session, session.begin():
            row = self._get(session, job_id, collection_id=collection_id, lock=True)
            if row.status not in ("ready", "cancelled"):
                row.status = "cancelled"
                row.revision = uuid4()
                row.source = None
                row.source_expires_at = None
                row.lease_token = row.lease_until = None
                row.error_code = row.error = None
                row.updated_at = row.terminal_at = self.clock()
            return self._dto(row)

    def retry(self, job_id, *, collection_id=UNSET) -> IngestionJob:
        with Session(self.engine) as session, session.begin():
            self._admission_lock(session)
            row = self._get(
                session,
                job_id,
                collection_id=collection_id,
                lock=True,
                include_source=True,
            )
            if row.status in ACTIVE:
                return self._dto(row)
            if row.status != "failed":
                raise IngestionConflict(
                    "Only failed jobs can be retried; upload this file again if needed."
                )
            if (
                row.source is None
                or row.source_expires_at is None
                or row.source_expires_at <= self.clock()
            ):
                raise IngestionConflict(
                    "The retained source has expired. Please upload the file again."
                )
            self._admit(session)
            row.status, row.stage = "pending", "queued"
            row.revision = uuid4()
            row.attempts = row.completed_units = 0
            row.total_units = row.error_code = row.error = row.terminal_at = None
            row.lease_token = row.lease_until = row.source_expires_at = None
            row.available_at = row.updated_at = self.clock()
            return self._dto(row)

    def claim(
        self, *, job_id=None, revision=None, execution_token=None
    ) -> ClaimedIngestionJob | None:
        now = self.clock()
        with Session(self.engine) as session, session.begin():
            self._admission_lock(session)
            running = session.scalar(
                select(func.count())
                .select_from(DocumentIngestionJob)
                .where(
                    DocumentIngestionJob.status == "processing",
                    DocumentIngestionJob.lease_until > now,
                )
            )
            if running >= self._setting("ingestion_max_running", 1):
                return None
            row = session.scalar(
                select(DocumentIngestionJob)
                .where(
                    *(
                        [
                            DocumentIngestionJob.id == job_id,
                            DocumentIngestionJob.revision == revision,
                        ]
                        if job_id is not None
                        else []
                    ),
                    or_(
                        and_(
                            DocumentIngestionJob.status == "pending",
                            DocumentIngestionJob.available_at <= now,
                        ),
                        and_(
                            DocumentIngestionJob.status == "processing",
                            DocumentIngestionJob.lease_until <= now,
                        ),
                    ),
                )
                .order_by(DocumentIngestionJob.created_at, DocumentIngestionJob.id)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if row is None:
                return None
            if row.attempts >= MAX_ATTEMPTS:
                self._failure(
                    row,
                    "interrupted_attempts_exhausted",
                    "Processing was interrupted repeatedly. Retry to start a new attempt.",
                    transient=False,
                    retain_source=True,
                )
                return None
            if row.source is None:
                self._failure(
                    row,
                    "source_unavailable",
                    "Source is unavailable. Please upload the file again.",
                    transient=False,
                    retain_source=False,
                )
                return None
            row.status, row.stage = "processing", "extracting"
            row.completed_units, row.total_units = 0, None
            row.attempts += 1
            row.lease_token = execution_token or uuid4()
            row.lease_until = now + timedelta(seconds=LEASE_SECONDS)
            row.updated_at = now
            row.source_expires_at = row.error_code = row.error = None
            return ClaimedIngestionJob(
                row.id,
                row.revision,
                row.lease_token,
                row.filename,
                row.collection_id,
                row.source,
            )

    # Il tentativo corrente può aggiornare il job finché il suo lease resta valido.
    def _fence(self, claim):
        return (
            DocumentIngestionJob.id == claim.id,
            DocumentIngestionJob.revision == claim.revision,
            DocumentIngestionJob.lease_token == claim.lease_token,
            DocumentIngestionJob.status == "processing",
            DocumentIngestionJob.lease_until > self.clock(),
            DocumentIngestionJob.collection_id == claim.collection_id,
        )

    def current(self, claim) -> bool:
        with Session(self.engine) as session:
            return (
                session.scalar(
                    select(DocumentIngestionJob.id).where(*self._fence(claim))
                )
                is not None
            )

    def heartbeat(self, claim) -> bool:
        with Session(self.engine) as session, session.begin():
            return (
                session.scalar(
                    update(DocumentIngestionJob)
                    .where(*self._fence(claim))
                    .values(lease_until=self.clock() + timedelta(seconds=LEASE_SECONDS))
                    .returning(DocumentIngestionJob.id)
                )
                is not None
            )

    def progress(self, claim, stage, completed, total=None) -> bool:
        with Session(self.engine) as session, session.begin():
            return (
                session.scalar(
                    update(DocumentIngestionJob)
                    .where(*self._fence(claim))
                    .values(
                        stage=stage,
                        completed_units=completed,
                        total_units=total,
                        updated_at=self.clock(),
                    )
                    .returning(DocumentIngestionJob.id)
                )
                is not None
            )

    def _failure(self, row, code, error, *, transient, retain_source):
        now = self.clock()
        row.status = (
            "pending" if transient and row.attempts < MAX_ATTEMPTS else "failed"
        )
        row.error_code, row.error = code, error
        row.lease_token = row.lease_until = None
        row.updated_at = now
        if row.status == "pending":
            row.stage, row.completed_units, row.total_units = "queued", 0, None
            row.available_at = now + timedelta(seconds=5 * 2**row.attempts)
        else:
            row.terminal_at = now
            row.source_expires_at = (
                now
                + timedelta(hours=self._setting("ingestion_source_retention_hours", 24))
                if retain_source
                else None
            )
            if not retain_source:
                row.source = None

    def fail(
        self, claim, *, error_code, error, transient=False, retain_source=True
    ) -> bool:
        with Session(self.engine) as session, session.begin():
            row = session.scalar(
                select(DocumentIngestionJob)
                .where(*self._fence(claim))
                .with_for_update()
            )
            if row is None:
                return False
            self._failure(
                row, error_code, error, transient=transient, retain_source=retain_source
            )
            return True

    def publish(self, claim, document, pages, chunks, *, stop_event=None) -> bool:
        from .document.postgres import PostgresDocumentRepository

        if document.id != claim.id or document.collection_id != claim.collection_id:
            raise ValueError("Document identity must match the claimed job.")
        if not any(chunk.embedding is not None for chunk in chunks):
            raise ValueError("Document has no searchable vector leaves.")
        with Session(self.engine) as session, session.begin():
            if (
                claim.collection_id is not None
                and session.scalar(
                    select(CollectionModel.id)
                    .where(CollectionModel.id == claim.collection_id)
                    .with_for_update()
                )
                is None
            ):
                return False
            row = session.scalar(
                select(DocumentIngestionJob)
                .where(*self._fence(claim))
                .with_for_update()
            )
            if row is None or (stop_event is not None and stop_event.is_set()):
                return False
            # Il salvataggio del documento e la chiusura del job sono atomici.
            PostgresDocumentRepository(
                session,
                auto_graph_index=self._setting("graph_auto_index", False),
                embedding_model=self._setting("embedding_model", None),
            ).insert(document, pages, chunks, commit=False)
            # The row lock fences cancellation; recheck time/stop before commit.
            if row.lease_until <= self.clock() or (
                stop_event is not None and stop_event.is_set()
            ):
                raise InterruptedError("Ingestion stopped before publication.")
            row.status, row.stage = "ready", "complete"
            row.completed_units = row.total_units = 1
            row.document_id = document.id
            row.source = row.source_expires_at = row.lease_token = row.lease_until = (
                None
            )
            row.error_code = row.error = None
            row.updated_at = row.terminal_at = self.clock()
            return True

    def cleanup(self, batch_size=100):
        now = self.clock()
        with Session(self.engine) as session, session.begin():
            expired_sources = session.scalars(
                select(DocumentIngestionJob)
                .options(defer(DocumentIngestionJob.source))
                .where(
                    DocumentIngestionJob.status.in_(TERMINAL),
                    DocumentIngestionJob.source_expires_at <= now,
                )
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            ).all()
            for row in expired_sources:
                row.source = row.source_expires_at = None
            old = session.scalars(
                select(DocumentIngestionJob)
                .options(defer(DocumentIngestionJob.source))
                .where(
                    DocumentIngestionJob.status.in_(TERMINAL),
                    DocumentIngestionJob.terminal_at
                    <= now
                    - timedelta(days=self._setting("ingestion_job_retention_days", 7)),
                )
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            ).all()
            for row in old:
                session.delete(row)
