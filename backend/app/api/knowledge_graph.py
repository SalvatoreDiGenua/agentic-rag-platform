from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..database.document import DocumentModel
from ..database.knowledge_graph import (
    DocumentKnowledgeGraphModel,
    GraphIndexAttemptModel,
)
from ..dependencies.config import get_settings
from ..dependencies.database import get_session
from ..knowledge_graph.indexing import index_in_background
from ..knowledge_graph.rdf import ONTOLOGY_VERSION

router = APIRouter(tags=["knowledge-graph"])


class GraphIndexStatus(BaseModel):
    document_id: UUID
    status: Literal["not_indexed", "indexing", "ready", "failed", "stale"]
    snapshot_available: bool
    ontology_version: str
    elapsed_seconds: float | None = None
    triple_count: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class GraphStatistics(BaseModel):
    documents: int
    indexed_documents: int
    serialized_bytes: int
    available: bool
    ontology_version: str
    hops: int


def _check_document(session: Session, document_id: UUID) -> None:
    if (
        session.scalar(select(DocumentModel.id).where(DocumentModel.id == document_id))
        is None
    ):
        raise HTTPException(status_code=404, detail="Document not found")


@router.get("/stats", response_model=GraphStatistics)
def graph_statistics(
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> GraphStatistics:
    graph = DocumentKnowledgeGraphModel
    count, size = session.execute(
        select(
            func.count(),
            func.coalesce(func.sum(func.octet_length(graph.asserted_turtle)), 0),
        )
        .select_from(graph)
        .where(graph.ontology_version == ONTOLOGY_VERSION)
    ).one()
    return GraphStatistics(
        documents=session.scalar(select(func.count()).select_from(DocumentModel)),
        indexed_documents=count,
        serialized_bytes=size,
        available=bool(count and size <= settings.graph_retrieval_max_bytes),
        ontology_version=ONTOLOGY_VERSION,
        hops=settings.graph_retrieval_hops,
    )


@router.get("/documents/{document_id}", response_model=GraphIndexStatus)
def graph_index_status(
    document_id: UUID, session: Annotated[Session, Depends(get_session)]
) -> GraphIndexStatus:
    _check_document(session, document_id)
    snapshot_version = session.scalar(
        select(DocumentKnowledgeGraphModel.ontology_version).where(
            DocumentKnowledgeGraphModel.document_id == document_id
        )
    )
    attempt = session.get(GraphIndexAttemptModel, document_id)
    available = snapshot_version == ONTOLOGY_VERSION
    state = (
        "ready"
        if available
        else "stale"
        if snapshot_version is not None
        else "not_indexed"
    )
    stats = {}
    if attempt is not None and attempt.ontology_version == ONTOLOGY_VERSION:
        state = attempt.status
        if state == "indexing" and datetime.now(UTC) - attempt.started_at > timedelta(
            minutes=12
        ):
            state = "stale"
        stats = {
            name: getattr(attempt, name)
            for name in (
                "elapsed_seconds",
                "triple_count",
                "input_tokens",
                "output_tokens",
            )
        }
    return GraphIndexStatus(
        document_id=document_id,
        status=state,
        snapshot_available=available,
        ontology_version=ONTOLOGY_VERSION,
        **stats,
    )


@router.post("/documents/{document_id}/reindex", status_code=202)
def reindex_document(
    document_id: UUID,
    tasks: BackgroundTasks,
    session: Annotated[Session, Depends(get_session)],
) -> None:
    _check_document(session, document_id)
    tasks.add_task(index_in_background, document_id)
