from langchain.tools import tool, ToolRuntime
from pydantic import BaseModel
from dataclasses import dataclass
from ...services.retrieval import RetrievalService
from ...models.document import DocumentRetrievedChunks
from ...models.types import NonEmptyString
from typing import Literal

SearchKnowledgeBaseSearchMode = Literal["strict", "normal", "relaxed"]


@dataclass
class SearchKnowledgeBaseContext:
    retrieval_service: RetrievalService


class SearchKnowledgeBaseRequest(BaseModel):
    query: NonEmptyString
    search_depth: SearchKnowledgeBaseSearchMode


type SearchKnowledgeBaseResponse = tuple[str, DocumentRetrievedChunks]


def get_score_threshold_from_search_depth(
    search_depth: SearchKnowledgeBaseSearchMode,
) -> float:
    if search_depth == "strict":
        return 0.7
    elif search_depth == "normal":
        return 0.5
    elif search_depth == "relaxed":
        return 0.3
    else:
        return 0.2


@tool(
    name_or_callable="search_knowledge_base",
    description="""Cerca nella knowledge base le informazioni necessarie per rispondere alla domanda dell'utente.
                    Utilizza questo tool quando la risposta richiede informazioni contenute nei documenti.

                    Il parametro search_depth determina quanto deve essere restrittiva la ricerca:
                    - strict: utilizza solo risultati con elevata rilevanza.
                    - normal: utilizza risultati con rilevanza normale.
                    - relaxed: utilizza una soglia di rilevanza più bassa per ampliare la ricerca.

                    Se una ricerca non restituisce risultati sufficientemente rilevanti, puoi ripetere la ricerca con un livello meno restrittivo.
                """,
    args_schema=SearchKnowledgeBaseRequest,
    response_format="content_and_artifact",
)
def search_knowledge_base(
    query: NonEmptyString,
    search_depth: SearchKnowledgeBaseSearchMode,
    runtime: ToolRuntime[SearchKnowledgeBaseContext],
) -> SearchKnowledgeBaseResponse:
    resources: DocumentRetrievedChunks = runtime.context.retrieval_service.retrieve(
        query=query,
        score_threshold=get_score_threshold_from_search_depth(search_depth),
    )

    content = "\n\n".join(
        [
            f"[Documento: {resource.document_name}, pagina: {resource.page_number}]\n{resource.text}"
            for resource in resources
        ]
    )
    return (
        content,
        resources,
    )
