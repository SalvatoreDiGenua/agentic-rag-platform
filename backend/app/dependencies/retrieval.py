from collections.abc import Callable

from fastapi import Depends
from sqlalchemy import Engine
from ..config import Settings
from ..knowledge_graph.graph_retrieval import GraphRetrieval
from ..services.retrieval import RetrievalService
from ..services.embedding import EmbeddingService
from ..services.reranker import RerankerService
from ..repositories.document.repository import DocumentRepository
from .embedding import get_embedding_service
from .document import get_document_repository
from .reranker import get_reranker_service
from .config import get_settings
from .database import get_engine


def get_query_embedding_factory() -> Callable[[], EmbeddingService]:
    return get_embedding_service


def get_query_reranker_factory() -> Callable[[], RerankerService | None]:
    return get_reranker_service


def get_retrieval_service(
    document_repository: DocumentRepository = Depends(get_document_repository),
    engine: Engine = Depends(get_engine),
    settings: Settings = Depends(get_settings),
    embedding_factory: Callable[[], EmbeddingService] = Depends(
        get_query_embedding_factory
    ),
    reranker_factory: Callable[[], RerankerService | None] = Depends(
        get_query_reranker_factory
    ),
) -> RetrievalService:
    return RetrievalService(
        embedding_service=None,
        document_repository=document_repository,
        embedding_factory=embedding_factory,
        reranker_factory=reranker_factory,
        graph_retrieval=GraphRetrieval(
            engine,
            max_bytes=settings.graph_retrieval_max_bytes,
            hops=settings.graph_retrieval_hops,
        ),
    )
