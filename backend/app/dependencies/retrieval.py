from fastapi import Depends
from ..services.retrieval import RetrievalService
from ..services.embedding import EmbeddingService
from ..services.reranker import RerankerService
from ..repositories.document.repository import DocumentRepository
from .embedding import get_embedding_service
from .document import get_document_repository
from .reranker import get_reranker_service


def get_retrieval_service(
    embedding_service: EmbeddingService = Depends(get_embedding_service),
    document_repository: DocumentRepository = Depends(get_document_repository),
    reranker_service: RerankerService | None = Depends(get_reranker_service),
) -> RetrievalService:
    return RetrievalService(
        embedding_service=embedding_service,
        document_repository=document_repository,
        reranker_service=reranker_service,
    )
