from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import Settings
from ..database.document import DocumentModel
from ..database.knowledge_graph import (
    DocumentKnowledgeGraphModel,
    GraphIndexAttemptModel,
)
from ..dependencies.config import get_settings
from ..dependencies.database import get_session
from ..dependencies.scope import get_collection_scope
from ..knowledge_graph.repository import GraphRepository, GraphScopeUnavailable
from ..repositories.collection import CollectionRepository
from ..services.collection import CollectionService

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


def _check_document(
    session: Session, document_id: UUID, collection_id: UUID | None = None
) -> DocumentModel:
    document = session.get(DocumentModel, document_id)
    if document is None or (
        collection_id is not None and document.collection_id != collection_id
    ):
        raise HTTPException(status_code=404, detail="Document not found")
    return document


def _ontology(session: Session, collection_id: UUID | None) -> tuple[str, str | None]:
    try:
        return GraphRepository(
            session, collection_id=collection_id, scoped=True
        )._ontology()
    except GraphScopeUnavailable:
        raise HTTPException(409, "Collection ontology is unavailable") from None


@router.get("/stats", response_model=GraphStatistics)
def graph_statistics(
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    collection_id: UUID | None = Depends(get_collection_scope),
) -> GraphStatistics:
    graph = DocumentKnowledgeGraphModel
    version, ontology = _ontology(session, collection_id)
    count, size = session.execute(
        select(
            func.count(),
            func.coalesce(func.sum(func.octet_length(graph.asserted_turtle)), 0),
        )
        .select_from(graph)
        .join(DocumentModel, DocumentModel.id == graph.document_id)
        .where(
            graph.ontology_version == version,
            DocumentModel.collection_id == collection_id,
        )
    ).one()
    size += len(ontology.encode("utf-8")) if ontology else 0
    documents = session.scalar(
        select(func.count())
        .select_from(DocumentModel)
        .where(DocumentModel.collection_id == collection_id)
    )
    return GraphStatistics(
        documents=documents,
        indexed_documents=count,
        serialized_bytes=size,
        available=bool(
            collection_id is not None
            and count
            and count == documents
            and size <= settings.graph_retrieval_max_bytes
        ),
        ontology_version=version,
        hops=settings.graph_retrieval_hops,
    )


@router.get("/documents/{document_id}", response_model=GraphIndexStatus)
def graph_index_status(
    document_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    collection_id: UUID | None = Depends(get_collection_scope),
) -> GraphIndexStatus:
    document = _check_document(session, document_id, collection_id)
    version, _ = _ontology(session, document.collection_id)
    snapshot_version = session.scalar(
        select(DocumentKnowledgeGraphModel.ontology_version).where(
            DocumentKnowledgeGraphModel.document_id == document_id
        )
    )
    attempt = session.get(GraphIndexAttemptModel, document_id)
    available = snapshot_version == version
    state = (
        "ready"
        if available
        else "stale"
        if snapshot_version is not None
        else "not_indexed"
    )
    stats = {}
    if attempt is not None and attempt.ontology_version == version:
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
        ontology_version=version,
        **stats,
    )


@router.post("/documents/{document_id}/reindex", status_code=202)
def reindex_document(
    document_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    collection_id: UUID | None = Depends(get_collection_scope),
) -> None:
    document = _check_document(session, document_id, collection_id)
    if document.collection_id is None:
        raise HTTPException(409, "Add the document to a collection to index its graph")
    service = CollectionService(CollectionRepository(session))
    service.repository.get(document.collection_id, lock=True)
    current = session.scalar(
        select(DocumentModel).where(DocumentModel.id == document_id).with_for_update()
    )
    if current is None or current.collection_id != document.collection_id:
        raise HTTPException(409, "Document collection changed")
    # Rotate the attempt too: an in-flight extraction must not undo invalidation.
    session.execute(
        update(GraphIndexAttemptModel)
        .where(GraphIndexAttemptModel.document_id == document_id)
        .values(attempt_id=uuid4(), status="stale")
    )
    session.execute(
        update(DocumentKnowledgeGraphModel)
        .where(DocumentKnowledgeGraphModel.document_id == document_id)
        .values(ontology_version=f"invalidated:{uuid4()}")
    )
    service.queue_reindex(document.collection_id)
