from collections.abc import Callable
from uuid import UUID

from fastapi import Depends
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..knowledge_graph.graph_retrieval import GraphRetrieval
from ..repositories.document.postgres import PostgresDocumentRepository
from ..repositories.document.repository import DocumentRepository
from ..services.embedding import EmbeddingService, get_embedding_service
from ..services.reranker import RerankerService
from ..services.retrieval import RetrievalService
from .database import get_engine, get_session
from .document import get_document_repository
from .reranker import get_reranker_service
from .scope import get_collection_scope


def get_scoped_document_repository(
    collection_id: UUID | None = Depends(get_collection_scope),
    session: Session = Depends(get_session),
    repository: DocumentRepository = Depends(get_document_repository),
) -> DocumentRepository:
    # Il recupero su PostgreSQL applica sempre l'ambito, anche quando si cercano i soli
    # documenti indipendenti.
    if isinstance(repository, PostgresDocumentRepository):
        return PostgresDocumentRepository(
            session,
            collection_id=collection_id,
            scoped=True,
            embedding_model=repository.embedding_model,
        )
    return repository


# Le factory rinviano l'inizializzazione ai percorsi che richiedono davvero embedding o
# riordino.
def get_query_embedding_factory() -> Callable[[], EmbeddingService]:
    return get_embedding_service


def get_query_reranker_factory() -> Callable[[], RerankerService | None]:
    return get_reranker_service


def get_retrieval_service(
    document_repository: DocumentRepository = Depends(get_scoped_document_repository),
    engine: Engine = Depends(get_engine),
    settings: Settings = Depends(get_settings),
    embedding_factory: Callable[[], EmbeddingService] = Depends(
        get_query_embedding_factory
    ),
    reranker_factory: Callable[[], RerankerService | None] = Depends(
        get_query_reranker_factory
    ),
    collection_id: UUID | None = Depends(get_collection_scope),
) -> RetrievalService:
    def graph_retrieval(*, allow_partial: bool = False) -> GraphRetrieval:
        return GraphRetrieval(
            engine,
            max_bytes=settings.graph_retrieval_max_bytes,
            hops=settings.graph_retrieval_hops,
            collection_id=collection_id,
            scoped=True,
            verify_paths=getattr(settings, "graph_verify_paths", False),
            allow_partial=allow_partial,
        )

    return RetrievalService(
        embedding_service=None,
        document_repository=document_repository,
        embedding_factory=embedding_factory,
        reranker_factory=reranker_factory,
        graph_retrieval=graph_retrieval(),
        partial_graph_retrieval=(
            graph_retrieval(allow_partial=True)
            if getattr(settings, "graph_hybrid_allow_partial", False)
            else None
        ),
    )
