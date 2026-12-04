# L'API espone le asserzioni del grafo, lo stato dell'indice e la richiesta di
# riestrazione.
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..database.document import DocumentModel
from ..database.graph_checkpoint import (
    DocumentGraphExtractionCheckpointModel as Checkpoint,
)
from ..database.graph_checkpoint import (
    DocumentGraphWorkModel as GraphWork,
)
from ..database.knowledge_graph import (
    DocumentKnowledgeGraphModel,
    GraphIndexAttemptModel,
)
from ..dependencies.database import get_engine, get_session
from ..dependencies.scope import get_collection_scope
from ..knowledge_graph.checkpoints import EXTRACTION_FORMAT
from ..knowledge_graph.index_status import resolve_index_status
from ..knowledge_graph.repository import GraphRepository, GraphScopeUnavailable
from ..knowledge_graph.visualization import get_collection_visualization
from ..models.graph_visualization import CollectionGraphVisualization
from ..repositories.collection import CollectionRepository
from ..services.collection import CollectionService

router = APIRouter(tags=["knowledge-graph"])


@router.get(
    "/collections/{collection_id}/visualization",
    response_model=CollectionGraphVisualization,
    operation_id="get_collection_graph_visualization",
)
def get_collection_graph_visualization(
    collection_id: UUID,
    engine: Annotated[Engine, Depends(get_engine)],
    settings: Annotated[Settings, Depends(get_settings)],
    document_id: UUID | None = None,
) -> CollectionGraphVisualization:
    try:
        return get_collection_visualization(
            engine, settings, collection_id, document_id
        )
    except GraphScopeUnavailable as error:
        status, detail = {
            "collection_not_found": (404, "Collection not found"),
            "document_not_found": (404, "Document not found"),
        }.get(str(error), (409, "Collection ontology is unavailable"))
        raise HTTPException(status, detail) from None


class GraphIndexStatus(BaseModel):
    document_id: UUID
    status: Literal["not_indexed", "queued", "indexing", "ready", "failed", "stale"]
    snapshot_available: bool
    ontology_version: str
    elapsed_seconds: float | None = None
    triple_count: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    attempt_id: UUID | None = None
    completed_chunks: int = 0
    total_chunks: int | None = None
    error: str | None = None
    can_reindex: bool = False
    reindex_scope: Literal["collection"] | None = None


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
        ).active_ontology()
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
    work = session.get(GraphWork, document_id)
    # Stato del tentativo e disponibilità del grafo pubblicato derivano da fonti distinte.
    state, available = resolve_index_status(
        version,
        snapshot_version,
        now=datetime.now(UTC),
        attempt_version=attempt.ontology_version if attempt is not None else None,
        attempt_status=attempt.status if attempt is not None else None,
        started_at=attempt.started_at if attempt is not None else None,
        work_version=work.ontology_version if work is not None else None,
        extraction_format=work.extraction_format if work is not None else None,
    )
    stats = {}
    if attempt is not None and attempt.ontology_version == version:
        stats = {
            name: getattr(attempt, name)
            for name in (
                "elapsed_seconds",
                "triple_count",
                "input_tokens",
                "output_tokens",
            )
        }
        stats["attempt_id"] = attempt.attempt_id
    if work is not None and work.ontology_version == version:
        stats.update(
            completed_chunks=work.completed_chunks,
            total_chunks=work.total_chunks,
            error=work.error,
        )
        if work.extraction_format != EXTRACTION_FORMAT:
            stats.update(completed_chunks=0, total_chunks=None, error=None)
    return GraphIndexStatus(
        document_id=document_id,
        status=state,
        snapshot_available=available,
        ontology_version=version,
        can_reindex=document.collection_id is not None,
        reindex_scope="collection" if document.collection_id is not None else None,
        **stats,
    )


@router.post("/documents/{document_id}/reindex", status_code=202)
def reindex_document(
    document_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    collection_id: UUID | None = Depends(get_collection_scope),
    force: bool = False,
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
    version, _ = _ontology(session, document.collection_id)
    values = {
        "attempt_id": uuid4(),
        "status": "queued",
        "ontology_version": version,
        "started_at": datetime.now(UTC),
        "elapsed_seconds": None,
        "triple_count": None,
        "input_tokens": None,
        "output_tokens": None,
    }
    attempt = insert(GraphIndexAttemptModel).values(document_id=document_id, **values)
    session.execute(
        attempt.on_conflict_do_update(
            index_elements=[GraphIndexAttemptModel.document_id], set_=values
        )
    )
    work = session.get(GraphWork, document_id)
    reset = (
        work is None
        or work.ontology_version != version
        or work.extraction_format != EXTRACTION_FORMAT
    )
    # Riusa i checkpoint solo quando formato e ontologia coincidono e il ricalcolo non è
    # forzato.
    if force or reset:
        session.execute(delete(Checkpoint).where(Checkpoint.document_id == document_id))
    if work is None:
        work = GraphWork(document_id=document_id)
        session.add(work)
    work.ontology_version = version
    work.extraction_format = EXTRACTION_FORMAT
    work.failure_count = 0
    work.error = None
    if force or reset:
        work.completed_chunks = 0
        work.total_chunks = None
    # Il worker opera su un job di raccolta, anche quando la richiesta parte da un solo documento.
    service.queue_reindex(document.collection_id)
