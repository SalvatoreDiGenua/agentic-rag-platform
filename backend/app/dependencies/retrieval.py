from fastapi import Depends
from ..services.retrieval import RetrievalService
from ..services.embedding import EmbeddingService
from ..repositories.document.repository import DocumentRepository
from .embedding import get_embedding_service
from .document import get_document_repository


def get_retrieval_service(
    embedding_service: EmbeddingService = Depends(get_embedding_service),
    document_repository: DocumentRepository = Depends(get_document_repository),
) -> RetrievalService:
    return RetrievalService(
        embedding_service=embedding_service, document_repository=document_repository
    )
