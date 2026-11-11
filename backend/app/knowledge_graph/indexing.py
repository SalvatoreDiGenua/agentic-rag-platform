"""Build a semantic snapshot from already indexed document pages and chunks."""

import argparse
import logging
from datetime import UTC, datetime
from time import perf_counter
from uuid import UUID, uuid4

from langchain_core.exceptions import OutputParserException
from openai import OpenAIError
from rdflib import Graph
from sqlalchemy import Engine, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..database import conversation  # noqa: F401  (register ORM relationships)
from ..database.document import DocumentChunkModel, DocumentModel, DocumentPageModel
from ..database.knowledge_graph import GraphIndexAttemptModel
from ..dependencies.config import get_settings
from ..dependencies.database import get_engine
from ..dependencies.open_ai_model import build_open_ai_model
from ..models.document import DocumentChunk, DocumentPage
from .extraction import KnowledgeExtractor
from .rdf import ONTOLOGY_VERSION
from .repository import GraphRepository

logger = logging.getLogger(__name__)
INDEX_ERRORS = (
    LookupError,
    ValueError,
    OutputParserException,
    OpenAIError,
    SQLAlchemyError,
    TimeoutError,
)


def index_document(
    engine: Engine, extractor: KnowledgeExtractor, document_id: UUID
) -> Graph:
    started = perf_counter()
    extractor.token_usage = None
    attempt_id = uuid4()
    model = GraphIndexAttemptModel
    values = {
        "attempt_id": attempt_id,
        "status": "indexing",
        "ontology_version": ONTOLOGY_VERSION,
        "started_at": datetime.now(UTC),
        "elapsed_seconds": None,
        "triple_count": None,
        "input_tokens": None,
        "output_tokens": None,
    }
    with Session(engine) as session, session.begin():
        attempt = insert(model).values(document_id=document_id, **values)
        session.execute(
            attempt.on_conflict_do_update(
                index_elements=[model.document_id], set_=values
            )
        )

    def finish(graph: Graph | None) -> None:
        input_tokens, output_tokens = extractor.token_usage or (None, None)
        with Session(engine) as session, session.begin():
            document = session.scalar(
                select(DocumentModel.id)
                .where(DocumentModel.id == document_id)
                .with_for_update(read=True, key_share=True)
            )
            if document is None:
                return
            completed = session.scalar(
                update(model)
                .where(model.document_id == document_id, model.attempt_id == attempt_id)
                .values(
                    status="ready" if graph is not None else "failed",
                    elapsed_seconds=perf_counter() - started,
                    triple_count=len(graph) if graph is not None else None,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )
                .returning(model.attempt_id)
            )
            if completed is not None and graph is not None:
                GraphRepository(session).replace(document_id, graph)

    try:
        graph = _extract_document(engine, extractor, document_id)
        finish(graph)
    except INDEX_ERRORS:
        finish(None)
        raise
    return graph


def _extract_document(
    engine: Engine, extractor: KnowledgeExtractor, document_id: UUID
) -> Graph:
    with Session(engine) as session:
        if (
            session.scalar(
                select(DocumentModel.id).where(DocumentModel.id == document_id)
            )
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
                chunk.id,
                chunk.page_id,
                chunk.chunk_index,
                chunk.text,
                chunk.source_spans,
            )
            .join(DocumentPageModel)
            .where(
                DocumentPageModel.document_id == document_id,
                chunk.embedding.is_not(None),
            )
            .order_by(DocumentPageModel.page_number, chunk.chunk_index)
        )
        chunks = [DocumentChunk(**row._mapping, embedding=None) for row in rows]

    # LLM calls run without a database connection or transaction held open.
    return extractor.extract(document_id, pages, chunks)


def _make_extractor() -> KnowledgeExtractor:
    settings = get_settings()
    indexing_settings = settings.model_copy(
        update={"llm_reasoning_effort": settings.graph_index_reasoning_effort}
    )
    model = build_open_ai_model(indexing_settings, timeout=45, max_retries=1)
    return KnowledgeExtractor.from_model(
        model, max_concurrency=settings.graph_index_max_concurrency
    )


def index_in_background(document_id: UUID) -> None:
    try:
        index_document(get_engine(), _make_extractor(), document_id)
    except INDEX_ERRORS as error:
        logger.error(
            "Graph indexing failed document=%s error=%s",
            document_id,
            type(error).__name__,
        )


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
    for document_id in document_ids:
        started = perf_counter()
        try:
            graph = index_document(engine, extractor, document_id)
        except INDEX_ERRORS as error:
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
