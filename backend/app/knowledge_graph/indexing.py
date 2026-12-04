# L'indicizzazione salva il lavoro a blocchi e pubblica il grafo solo se documento e
# revisione sono ancora correnti.

"""Build a semantic snapshot from already indexed document pages and chunks."""

import argparse
import logging
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Event
from time import perf_counter
from uuid import UUID, uuid4

from langchain_core.exceptions import OutputParserException
from openai import OpenAIError
from rdflib import Graph
from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import conversation  # noqa: F401  (register ORM relationships)
from ..database.collection import CollectionModel
from ..database.connection import get_engine
from ..database.document import DocumentChunkModel, DocumentModel, DocumentPageModel
from ..database.graph_checkpoint import (
    DocumentGraphExtractionCheckpointModel as Checkpoint,
)
from ..database.graph_checkpoint import (
    DocumentGraphWorkModel as GraphWork,
)
from ..database.knowledge_graph import GraphIndexAttemptModel
from ..models.document import DocumentChunk, DocumentPage
from ..models.ontology import OntologySchema
from ..repositories.collection import DIVERSE_SAMPLE_POLICY
from ..services.open_ai_model import build_open_ai_model
from .checkpoints import (
    EXTRACTION_FORMAT,
    MAX_DOCUMENT_FAILURES,
    GraphCollectionFailed,
    GraphContinuation,
    GraphJobFence,
    GraphWorkStopped,
    check_job,
    check_stop,
)
from .domain_ontology import DomainVocabulary
from .extraction import ExtractionCounts, KnowledgeExtractor
from .rdf import ONTOLOGY_VERSION
from .repository import GraphRepository, select_approved_ontology

logger = logging.getLogger(__name__)
INDEX_ERRORS = (
    LookupError,
    ValueError,
    OutputParserException,
    OpenAIError,
    SQLAlchemyError,
    TimeoutError,
)


class StaleGraphIndex(LookupError):
    """Membership, ontology or attempt changed while the LLM was running."""


@dataclass(frozen=True)
class IndexScope:
    collection_id: UUID | None
    ontology_version: str
    vocabulary: DomainVocabulary | None = None
    expand_acronym_connectors: bool = False


def _resolve_scope(session: Session, document_id: UUID) -> IndexScope:
    document = session.get(DocumentModel, document_id)
    if document is None:
        raise LookupError("Document not found.")
    if document.collection_id is None:
        return IndexScope(None, ONTOLOGY_VERSION)
    collection = session.get(CollectionModel, document.collection_id)
    if collection is None:
        raise LookupError("Collection not found.")
    if collection.active_ontology_id is None:
        return IndexScope(collection.id, ONTOLOGY_VERSION)
    ontology = session.scalar(
        select_approved_ontology(collection.id, collection.active_ontology_id)
    )
    if ontology is None:
        raise ValueError("Collection active ontology is invalid.")
    return IndexScope(
        collection.id,
        str(ontology.id),
        DomainVocabulary(
            OntologySchema.model_validate(ontology.schema_json), collection.id
        ),
        ontology.generation_metadata.get("sample_policy") == DIVERSE_SAMPLE_POLICY,
    )


def _scope_is_current(session: Session, document_id: UUID, scope: IndexScope) -> bool:
    # Approval locks the collection row too. Hold it through the snapshot commit,
    # so approval cannot race between this check and writing the graph.
    if scope.collection_id is not None:
        collection = session.scalar(
            select(CollectionModel)
            .where(CollectionModel.id == scope.collection_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if (
            collection is None
            or str(collection.active_ontology_id or ONTOLOGY_VERSION)
            != scope.ontology_version
        ):
            return False
    document = session.scalar(
        select(DocumentModel)
        .where(DocumentModel.id == document_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return document is not None and document.collection_id == scope.collection_id


def index_document(
    engine: Engine,
    extractor: KnowledgeExtractor,
    document_id: UUID,
    *,
    expected_collection_id: UUID | None = None,
    job_fence: GraphJobFence | None = None,
    stop_event: Event | None = None,
) -> Graph:
    started = perf_counter()
    extractor.token_usage = None
    extractor.counts = ExtractionCounts()
    extraction_model = extractor.model_name
    attempt_id = uuid4()
    model = GraphIndexAttemptModel
    values = {
        "attempt_id": attempt_id,
        "status": "indexing",
        "started_at": datetime.now(UTC),
        "elapsed_seconds": None,
        "triple_count": None,
        "input_tokens": None,
        "output_tokens": None,
    }
    with Session(engine) as session, session.begin():
        check_stop(stop_event)
        scope = _resolve_scope(session, document_id)
        if (
            expected_collection_id is not None
            and scope.collection_id != expected_collection_id
        ):
            raise StaleGraphIndex(
                "Document no longer belongs to the requested collection."
            )
        # Publish the attempt under the same collection -> document lock order
        # as forced reindex invalidation and final snapshot replacement.
        if not _scope_is_current(session, document_id, scope):
            raise StaleGraphIndex("Graph indexing scope changed before execution.")
        check_job(session, job_fence, scope.collection_id, stop_event, lock=True)
        run_extractor = extractor.for_collection(scope.collection_id, scope.vocabulary)
        if scope.expand_acronym_connectors:
            run_extractor.expand_acronym_connectors = True
        work = session.get(GraphWork, document_id)
        if (
            work is None
            or work.ontology_version != scope.ontology_version
            or work.extraction_format != EXTRACTION_FORMAT
            or work.extraction_model != extraction_model
        ):
            session.execute(
                delete(Checkpoint).where(Checkpoint.document_id == document_id)
            )
            if work is None:
                work = GraphWork(document_id=document_id)
                session.add(work)
            work.ontology_version = scope.ontology_version
            work.extraction_format = EXTRACTION_FORMAT
            work.extraction_model = extraction_model
            work.failure_count = 0
            work.error = None
            work.completed_chunks = 0
            work.total_chunks = None
        if work.failure_count >= MAX_DOCUMENT_FAILURES:
            raise GraphCollectionFailed("Graph document exhausted its retry budget.")
        work.total_chunks = session.scalar(
            select(func.count())
            .select_from(DocumentChunkModel)
            .join(DocumentPageModel)
            .where(
                DocumentPageModel.document_id == document_id,
                DocumentChunkModel.embedding.is_not(None),
            )
        )
        values["ontology_version"] = scope.ontology_version
        attempt = insert(model).values(document_id=document_id, **values)
        session.execute(
            attempt.on_conflict_do_update(
                index_elements=[model.document_id], set_=values
            )
        )

    def guard(session, *, lock=False):
        check_job(session, job_fence, scope.collection_id, stop_event, lock=lock)
        current = session.scalar(
            select(model.attempt_id).where(model.document_id == document_id)
        )
        if current != attempt_id:
            raise GraphWorkStopped("Graph attempt is no longer current.")

    def check_current():
        with Session(engine) as session:
            guard(session)
            current_scope = _resolve_scope(session, document_id)
            if (
                current_scope.collection_id != scope.collection_id
                or current_scope.ontology_version != scope.ontology_version
            ):
                raise GraphWorkStopped("Graph ontology is no longer current.")

    # Un risultato parziale può sopravvivere al worker e venire riutilizzato al prossimo
    # tentativo.
    def checkpoint(chunk_id, payload, usage):
        with Session(engine) as session, session.begin():
            if not _scope_is_current(session, document_id, scope):
                raise GraphWorkStopped("Graph scope is no longer current.")
            guard(session, lock=True)
            tokens_in, tokens_out = usage or (None, None)
            statement = insert(Checkpoint).values(
                document_id=document_id,
                ontology_version=scope.ontology_version,
                extraction_format=EXTRACTION_FORMAT,
                chunk_id=chunk_id,
                payload=payload,
                input_tokens=tokens_in,
                output_tokens=tokens_out,
            )
            saved = session.scalar(
                statement.on_conflict_do_nothing().returning(Checkpoint.chunk_id)
            )
            work = session.get(GraphWork, document_id)
            if saved is not None:
                work.completed_chunks += 1
            work.error = None

    run_extractor.check_current = check_current
    run_extractor.stop_event = stop_event
    run_extractor.on_validated = checkpoint
    with Session(engine) as session:
        run_extractor.checkpoints = {
            row.chunk_id: row.payload
            for row in session.scalars(
                select(Checkpoint).where(
                    Checkpoint.document_id == document_id,
                    Checkpoint.ontology_version == scope.ontology_version,
                    Checkpoint.extraction_format == EXTRACTION_FORMAT,
                )
            )
        }

    # La pubblicazione ricontrolla il perimetro prima del salvataggio definitivo.
    def finish(graph: Graph | None, *, continuation=False) -> bool:
        input_tokens, output_tokens = run_extractor.token_usage or (None, None)
        with Session(engine) as session, session.begin():
            current = _scope_is_current(session, document_id, scope)
            if not current:
                raise GraphWorkStopped("Graph scope is no longer current.")
            guard(session, lock=True)
            work = session.get(GraphWork, document_id)
            if graph is None and not continuation:
                work.failure_count += 1
                work.error = (
                    "Graph extraction failed. Retry to resume validated progress."
                )
            elif graph is not None:
                work.error = None
            completed = session.scalar(
                update(model)
                .where(model.document_id == document_id, model.attempt_id == attempt_id)
                .values(
                    status="ready"
                    if graph is not None
                    else "queued"
                    if continuation
                    else "failed",
                    elapsed_seconds=perf_counter() - started,
                    triple_count=len(graph) if graph is not None else None,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )
                .returning(model.attempt_id)
            )
            if completed is not None and graph is not None and current:
                GraphRepository(session).replace(
                    document_id, graph, ontology_version=scope.ontology_version
                )
            return completed is not None and current

    try:
        graph = _extract_document(engine, run_extractor, document_id)
    except GraphWorkStopped:
        raise
    except GraphContinuation:
        finish(None, continuation=True)
        raise
    except Exception as error:
        logger.warning(
            "Graph indexing failed document=%s error=%s",
            document_id,
            type(error).__name__,
        )
        finish(None)
        raise
    finally:
        extractor.token_usage = run_extractor.token_usage
        extractor.counts = run_extractor.counts
    if not finish(graph):
        raise StaleGraphIndex("Graph indexing attempt is stale.")
    return graph


def _extract_document(
    engine: Engine, extractor: KnowledgeExtractor, document_id: UUID
) -> Graph:
    with Session(engine) as session:
        pages, chunks = load_graph_source(session, document_id)

    # La chiamata al modello avviene dopo il rilascio della connessione.
    return extractor.extract(document_id, pages, chunks)


def load_graph_source(
    session: Session, document_id: UUID
) -> tuple[list[DocumentPage], list[DocumentChunk]]:
    if (
        session.scalar(select(DocumentModel.id).where(DocumentModel.id == document_id))
        is None
    ):
        raise LookupError("Document not found.")
    pages = [
        DocumentPage.model_validate(page, from_attributes=True)
        for page in session.scalars(
            select(DocumentPageModel)
            .where(DocumentPageModel.document_id == document_id)
            .order_by(DocumentPageModel.page_number)
        )
    ]
    chunk = DocumentChunkModel
    rows = session.execute(
        select(
            chunk.id, chunk.page_id, chunk.chunk_index, chunk.text, chunk.source_spans
        )
        .join(DocumentPageModel)
        .where(
            DocumentPageModel.document_id == document_id,
            chunk.embedding.is_not(None),
        )
        .order_by(DocumentPageModel.page_number, chunk.chunk_index)
    )
    return pages, [DocumentChunk(**row._mapping, embedding=None) for row in rows]


def _make_extractor() -> KnowledgeExtractor:
    settings = get_settings()
    indexing_settings = settings.model_copy(
        update={"llm_reasoning_effort": settings.graph_index_reasoning_effort}
    )
    model = build_open_ai_model(
        indexing_settings,
        model=settings.graph_extraction_model,
        timeout=45,
        max_retries=1,
    )
    extractor = KnowledgeExtractor.from_model(
        model,
        max_concurrency=settings.graph_index_max_concurrency,
        resolve_document_acronyms=settings.graph_resolve_document_aliases,
    )
    extractor.slice_seconds = settings.graph_index_slice_seconds
    return extractor


def index_in_background(document_id: UUID) -> None:
    try:
        engine = get_engine()
        with Session(engine) as session:
            # Independent documents intentionally do not enter ontology indexing.
            collection_id = session.scalar(
                select(DocumentModel.collection_id).where(
                    DocumentModel.id == document_id
                )
            )
        if collection_id is not None:
            index_document(
                engine,
                _make_extractor(),
                document_id,
                expected_collection_id=collection_id,
            )
    except INDEX_ERRORS as error:
        logger.error(
            "Graph indexing failed document=%s error=%s",
            document_id,
            type(error).__name__,
        )


def reindex_collection(
    engine: Engine,
    collection_id: UUID,
    extractor: KnowledgeExtractor | None = None,
    *,
    job_fence: GraphJobFence | None = None,
    stop_event: Event | None = None,
) -> list[UUID]:
    """Rebuild only incompatible collection snapshots, reusing stored chunks."""
    from ..database.knowledge_graph import DocumentKnowledgeGraphModel

    extraction_model = (
        extractor.model_name
        if extractor is not None
        else get_settings().graph_extraction_model
    )
    with Session(engine) as session:
        check_job(session, job_fence, collection_id, stop_event)
        collection = session.get(CollectionModel, collection_id)
        if collection is None:
            raise LookupError("Collection not found.")
        version = str(collection.active_ontology_id or ONTOLOGY_VERSION)
        snapshot = DocumentKnowledgeGraphModel
        rows = session.execute(
            select(
                DocumentModel.id,
                snapshot.ontology_version,
                GraphIndexAttemptModel.status,
                GraphIndexAttemptModel.ontology_version,
                GraphWork.ontology_version,
                GraphWork.extraction_format,
                GraphWork.failure_count,
                GraphWork.extraction_model,
            )
            .outerjoin(snapshot, snapshot.document_id == DocumentModel.id)
            .outerjoin(
                GraphIndexAttemptModel,
                GraphIndexAttemptModel.document_id == DocumentModel.id,
            )
            .outerjoin(GraphWork, GraphWork.document_id == DocumentModel.id)
            .where(
                DocumentModel.collection_id == collection_id,
            )
            .order_by(DocumentModel.id)
        ).all()
        document_ids = []
        exhausted = False
        for (
            identifier,
            snapshot_version,
            status,
            attempt_version,
            work_version,
            work_format,
            failures,
            work_model,
        ) in rows:
            reset = work_version != version or work_format != EXTRACTION_FORMAT
            eligible = (
                snapshot_version != version
                or (
                    attempt_version == version
                    and status in {"queued", "stale", "failed", "indexing"}
                )
                or (work_version is not None and reset)
            )
            if eligible:
                if (
                    not reset
                    and work_model == extraction_model
                    and (failures or 0) >= MAX_DOCUMENT_FAILURES
                ):
                    exhausted = True
                else:
                    document_ids.append(identifier)
    if not document_ids:
        if exhausted:
            raise GraphCollectionFailed(
                "Some document graphs exhausted their retry budget."
            )
        return []
    extractor = extractor or _make_extractor()
    pending = False
    for document_id in document_ids:
        check_stop(stop_event)
        try:
            index_document(
                engine,
                extractor,
                document_id,
                expected_collection_id=collection_id,
                job_fence=job_fence,
                stop_event=stop_event,
            )
        except (GraphWorkStopped, StaleGraphIndex):
            raise
        except GraphContinuation:
            pending = True
        except Exception:  # noqa: BLE001 - a failed document must not starve siblings
            with Session(engine) as session:
                work = session.get(GraphWork, document_id)
                if work is not None and work.failure_count < MAX_DOCUMENT_FAILURES:
                    pending = True
                else:
                    exhausted = True
    if pending:
        raise GraphContinuation("Validated graph work remains queued.")
    if exhausted:
        raise GraphCollectionFailed(
            "Some document graphs exhausted their retry budget."
        )
    return document_ids


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document-id", type=UUID, help="Rebuild just this document.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    engine = get_engine()
    extractor = _make_extractor()
    with Session(engine) as session:
        document_ids = (
            [args.document_id]
            if args.document_id is not None
            else session.scalars(
                select(DocumentModel.id).order_by(DocumentModel.id)
            ).all()
        )
    failed = False
    pending = deque(document_ids)
    while pending:
        document_id = pending.popleft()
        started = perf_counter()
        try:
            graph = index_document(engine, extractor, document_id)
        except GraphContinuation:
            pending.append(document_id)
            logger.info("Graph slice checkpointed document=%s; continuing", document_id)
        except Exception as error:  # noqa: BLE001 - CLI reports safe failures and continues siblings
            failed = True
            # Provider errors may include request data or document text.
            logger.error(
                "Graph indexing failed document=%s error=%s",
                document_id,
                type(error).__name__,
            )
        else:
            logger.info(
                "Graph indexed document=%s triples=%s elapsed_seconds=%.2f",
                document_id,
                len(graph),
                perf_counter() - started,
            )
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
