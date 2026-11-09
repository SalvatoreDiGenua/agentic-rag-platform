"""Build a semantic snapshot from already indexed document pages and chunks."""

import argparse
import logging
from time import perf_counter
from uuid import UUID

from langchain_core.exceptions import OutputParserException
from openai import OpenAIError
from rdflib import Graph
from sqlalchemy import Engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..database import conversation  # noqa: F401  (register ORM relationships)
from ..database.document import DocumentChunkModel, DocumentModel, DocumentPageModel
from ..dependencies.config import get_settings
from ..dependencies.database import get_engine
from ..dependencies.open_ai_model import build_open_ai_model
from ..models.document import DocumentChunk, DocumentPage
from .extraction import KnowledgeExtractor
from .repository import GraphRepository

logger = logging.getLogger(__name__)


def index_document(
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
    graph = extractor.extract(document_id, pages, chunks)
    with Session(engine) as session, session.begin():
        GraphRepository(session).replace(document_id, graph)
    return graph


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document-id", type=UUID, help="Rebuild just this document.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    engine = get_engine()
    model = build_open_ai_model(get_settings(), timeout=30, max_retries=1)
    extractor = KnowledgeExtractor.from_model(model)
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
        except (
            LookupError,
            ValueError,
            OutputParserException,
            OpenAIError,
            SQLAlchemyError,
        ) as error:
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
