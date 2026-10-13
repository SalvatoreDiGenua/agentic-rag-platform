from langchain.tools import tool, ToolRuntime
from pydantic import BaseModel
from dataclasses import dataclass
from langchain_openai import ChatOpenAI
from ...services.retrieval import RetrievalService
from ...repositories.document.repository import DocumentRepository
from ...models.document import DocumentRetrievedChunks
from ...models.types import NonEmptyString
from typing import Literal

SearchKnowledgeBaseSearchMode = Literal["strict", "normal", "relaxed"]


class SearchKnowledgeBase(BaseModel):
    score_threshold: float
    top_k: int


@dataclass
class SearchKnowledgeBaseContext:
    retrieval_service: RetrievalService
    document_repository: DocumentRepository
    model: ChatOpenAI


class SearchKnowledgeBaseRequest(BaseModel):
    query: NonEmptyString
    depth_search: SearchKnowledgeBaseSearchMode


type SearchKnowledgeBaseResponse = tuple[str, DocumentRetrievedChunks]


def get_search_config(
    depth_search: SearchKnowledgeBaseSearchMode,
) -> SearchKnowledgeBase:
    if depth_search == "strict":
        return SearchKnowledgeBase(score_threshold=0.7, top_k=5)

    if depth_search == "normal":
        return SearchKnowledgeBase(score_threshold=0.5, top_k=10)

    if depth_search == "relaxed":
        return SearchKnowledgeBase(score_threshold=0.3, top_k=15)

    raise SearchKnowledgeBase(score_threshold=0.5, top_k=10)


@tool(
    name_or_callable="search_knowledge_base",
    description="""Cerca nella knowledge base le informazioni necessarie per rispondere alla domanda dell'utente.
                    Utilizza questo tool quando la risposta richiede informazioni contenute nei documenti.

                    Scegli "depth_search" in base alla necessità:
                    - strict: soglia più alta; privilegia la precisione quando serve un'evidenza
                      puntuale o quando i risultati precedenti erano pertinenti ma poco specifici.
                    - normal: soglia predefinita per le normali domande informative.
                    - relaxed: soglia più bassa; amplia il recupero quando mancano risultati o
                      informazioni per coprire aspetti importanti della domanda.

                    Valuta pertinenza, copertura e duplicati, non soltanto il numero di chunk.
                    Per una domanda semplice può bastare una singola risorsa rilevante.
                    Se i risultati sono sufficienti, non effettuare altre ricerche.
                    Non ripetere query identiche o semanticamente equivalenti. Ogni nuova ricerca
                    deve avere uno scopo distinto, per esempio aumentare la precisione (strict)
                    oppure recuperare informazioni mancanti (relaxed).
                    Se le informazioni restano insufficienti, dichiara il limite della knowledge
                    base e non inventare informazioni.
                """,
    args_schema=SearchKnowledgeBaseRequest,
    response_format="content_and_artifact",
)
def search_knowledge_base(
    query: NonEmptyString,
    depth_search: SearchKnowledgeBaseSearchMode,
    runtime: ToolRuntime[SearchKnowledgeBaseContext],
) -> SearchKnowledgeBaseResponse:
    search_config = get_search_config(depth_search)
    resources: DocumentRetrievedChunks = runtime.context.retrieval_service.retrieve(
        query=query,
        score_threshold=search_config.score_threshold,
        top_k=search_config.top_k,
    )

    content = (
        f"""Nessun risultato sufficientemente rilevante è stato trovato nella knowledge base con
        depth_search="{depth_search}".
        """
        if not resources
        else "\n\n".join(
            [
                (
                    f"[Documento: {resource.document_name} | "
                    f"id pagina: {resource.page_id} | "
                    f"score di similarità: {resource.score:.3f}]\n"
                    f"{resource.text}"
                )
                for resource in resources
            ]
        )
    )

    return (
        content,
        resources,
    )
