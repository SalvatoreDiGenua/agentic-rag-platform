"""Reembed the stored searchable passages in one collection or the unassigned scope."""

import argparse
from itertools import batched
from math import isfinite
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from ..constants import VECTOR_DIMENSIONS
from . import initialize_db  # noqa: F401 (register ORM models)
from .document import DocumentChunkModel, DocumentModel, DocumentPageModel

if TYPE_CHECKING:
    from ..services.embedding import EmbeddingService


def reembed_collection(
    engine: Engine,
    embedding_service: "EmbeddingService",
    *,
    collection_id: UUID | None,
    embedding_model: str,
    batch_size: int,
) -> int:
    if not 1 <= batch_size <= 64:
        raise ValueError("Embedding batch size must be between 1 and 64.")
    queued = (
        select(DocumentModel.id, DocumentModel.embedding_model)
        .where(
            DocumentModel.collection_id == collection_id,
            DocumentModel.embedding_model.is_distinct_from(embedding_model),
        )
        .order_by(DocumentModel.id)
        .limit(1)
    )
    after = None
    updated = 0
    while True:
        with Session(engine) as session:
            candidate = (
                queued if after is None else queued.where(DocumentModel.id > after)
            )
            row = session.execute(candidate).one_or_none()
            if row is None:
                return updated
            document_id, previous_model = row
            leaves_query = (
                select(DocumentChunkModel.id, DocumentChunkModel.text)
                .join(DocumentPageModel)
                .where(
                    DocumentPageModel.document_id == document_id,
                    DocumentChunkModel.embedding.is_not(None),
                )
                .order_by(DocumentChunkModel.id)
            )
            leaves = session.execute(leaves_query).all()

        after = document_id
        if not leaves:
            continue
        # Il calcolo remoto avviene a sessione chiusa, così il database non resta in
        # attesa del modello.
        vectors = []
        for batch in batched(leaves, batch_size):
            embeddings = embedding_service.embed_many([leaf.text for leaf in batch])
            if len(embeddings) != len(batch):
                raise ValueError(
                    "Embedding batch cardinality does not match its input."
                )
            if any(
                len(vector) != VECTOR_DIMENSIONS or not all(isfinite(v) for v in vector)
                for vector in embeddings
            ):
                raise ValueError("Embedding vector has an invalid dimension or value.")
            vectors.extend(embeddings)

        with Session(engine) as session, session.begin():
            # Serialize publishers and deletion, then verify the leaves submitted
            # to the embedding service under the original collection scope.
            current = session.execute(
                select(DocumentModel.embedding_model)
                .where(
                    DocumentModel.id == document_id,
                    DocumentModel.collection_id == collection_id,
                )
                .with_for_update()
            ).one_or_none()
            if current is None or current.embedding_model == embedding_model:
                continue
            if (
                current.embedding_model != previous_model
                or session.execute(
                    leaves_query.with_for_update(of=DocumentChunkModel)
                ).all()
                != leaves
            ):
                raise RuntimeError(
                    f"Document {document_id} changed during reembedding. Rerun to resume."
                )
            session.execute(
                update(DocumentChunkModel),
                [
                    {"id": leaf.id, "embedding": vector}
                    for leaf, vector in zip(leaves, vectors, strict=True)
                ],
            )
            # Il cambio di modello e i nuovi vettori vengono pubblicati nella stessa
            # transazione.
            session.execute(
                update(DocumentModel)
                .where(DocumentModel.id == document_id)
                .values(embedding_model=embedding_model)
            )
        updated += 1


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--collection-id", type=UUID, help="Collection UUID to reembed.")
    scope.add_argument(
        "--unassigned",
        action="store_true",
        help="Reembed documents without a collection.",
    )
    args = parser.parse_args(argv)

    from ..config import get_settings
    from ..services.embedding import get_embedding_service
    from .connection import get_engine

    settings = get_settings()
    updated = reembed_collection(
        get_engine(),
        get_embedding_service(),
        collection_id=args.collection_id,
        embedding_model=settings.embedding_model,
        batch_size=settings.ingestion_embedding_batch_size,
    )
    print(f"Reembedded {updated} document(s) with {settings.embedding_model}.")


if __name__ == "__main__":
    main()
