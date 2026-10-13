from dataclasses import dataclass, field

from langchain_openai import ChatOpenAI

from ..repositories.document.repository import DocumentRepository
from ..services.retrieval import RetrievalService


@dataclass
class ConversationAgentContext:
    """Request-scoped dependencies and hard limits shared by conversation tools."""

    retrieval_service: RetrievalService
    document_repository: DocumentRepository
    model: ChatOpenAI
    search_count: int = 0
    searched_queries: list[str] = field(default_factory=list)
