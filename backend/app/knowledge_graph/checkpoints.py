# Ogni lavoro di indicizzazione può aggiornare il grafo soltanto con revisione e token
# di assegnazione ancora validi.

"""Small graph worker controls shared without importing the job service."""

from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Event
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database.collection import CollectionJobModel

EXTRACTION_FORMAT = 1
MAX_DOCUMENT_FAILURES = 3


class GraphContinuation(Exception):
    """Validated progress remains; schedule another bounded slice."""


class GraphWorkStopped(LookupError):
    """Work was stopped, revoked, expired or superseded; never a provider failure."""


class GraphCollectionFailed(Exception):
    """Only documents that exhausted their durable failure budget remain."""


@dataclass(frozen=True)
class GraphJobFence:
    id: UUID
    revision: UUID
    lease_token: UUID


def check_stop(stop_event: Event | None) -> None:
    if stop_event is not None and stop_event.is_set():
        raise GraphWorkStopped("Graph work stopped.")


def check_job(
    session: Session,
    fence: GraphJobFence | None,
    collection_id: UUID | None,
    stop_event: Event | None = None,
    *,
    lock: bool = False,
) -> None:
    check_stop(stop_event)
    if fence is None:
        return
    query = select(CollectionJobModel.id).where(
        CollectionJobModel.id == fence.id,
        CollectionJobModel.collection_id == collection_id,
        CollectionJobModel.kind == "reindex",
        CollectionJobModel.revision == fence.revision,
        CollectionJobModel.lease_token == fence.lease_token,
        CollectionJobModel.status == "processing",
        CollectionJobModel.lease_until > datetime.now(UTC),
    )
    if lock:
        query = query.with_for_update()
    if session.scalar(query) is None:
        raise GraphWorkStopped("Graph job lease is no longer current.")
