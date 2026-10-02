from langchain.tools import tool, ToolRuntime
from pydantic import BaseModel
from dataclasses import dataclass
from ..services.retrieval import RetrievalService
from ..models.document import DocumentRetrievedChunks


@dataclass
class SearchKnowledgeBaseContext:
    retrieval_service: RetrievalService


class SearchKnowledgeBaseRequest(BaseModel):
    query: str


@tool(
    name_or_callable="search_knowledge_base",
    description="Questo tool ricava le risorse per rispondere ad una domanda. Utilizzarlo a seguito di un nuovo messaggio",
    args_schema=SearchKnowledgeBaseRequest,
)
def search_knowledge_base(
    query: str, runtime: ToolRuntime[SearchKnowledgeBaseContext]
) -> DocumentRetrievedChunks:
    return runtime.context.retrieval_service.retrieve(query=query)
