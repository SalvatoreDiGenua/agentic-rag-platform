# Lo stato mostrato per un documento tiene conto della disponibilità del grafo e della
# versione dell'ontologia.

from datetime import datetime, timedelta

from .checkpoints import EXTRACTION_FORMAT


def resolve_index_status(
    version: str,
    snapshot_version: str | None,
    *,
    now: datetime,
    attempt_version: str | None,
    attempt_status: str | None,
    started_at: datetime | None,
    work_version: str | None,
    extraction_format: int | None,
) -> tuple[str, bool]:
    """Report the current attempt state independently of the retained snapshot."""
    available = snapshot_version == version
    status = (
        "ready"
        if available
        else "stale"
        if snapshot_version is not None
        else "not_indexed"
    )
    if attempt_version == version and attempt_status is not None:
        status = attempt_status
        if (
            status == "indexing"
            and started_at is not None
            and now - started_at > timedelta(minutes=12)
        ):
            status = "stale"
    if work_version == version and extraction_format != EXTRACTION_FORMAT:
        status = "queued"
    return status, available
