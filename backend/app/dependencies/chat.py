from fastapi import Depends

from ..repositories.document.repository import DocumentRepository
from ..services.chat import ChatService
from ..services.embedding import EmbeddingService, get_embedding_service
from ..services.embedding_visualization import EmbeddingVisualizationService
from ..services.llm import LLMService
from ..services.retrieval import RetrievalService
from .embedding_visualization import get_embedding_visualization_service
from .llm import get_llm_service
from .retrieval import get_retrieval_service, get_scoped_document_repository


# Il servizio di chat condivide con il recupero documentale lo stesso ambito della
# collezione.
def get_chat_service(
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
    llm_service: LLMService = Depends(get_llm_service),
    document_repository: DocumentRepository = Depends(get_scoped_document_repository),
    visualization_service: EmbeddingVisualizationService = Depends(
        get_embedding_visualization_service
    ),
) -> ChatService:
    return ChatService(
        retrieval_service=retrieval_service,
        embedding_service=embedding_service,
        llm_service=llm_service,
        document_repository=document_repository,
        visualization_service=visualization_service,
    )
