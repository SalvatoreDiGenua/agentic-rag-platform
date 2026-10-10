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
    depth_search: SearchKnowledgeBaseSearchMode


type SearchKnowledgeBaseResponse = tuple[str, DocumentRetrievedChunks]


def depth_get_score_threshold_from_search(
    depth_search: SearchKnowledgeBaseSearchMode,
) -> float:
    if depth_search == "strict":
        return 0.7
    elif depth_search == "normal":
        return 0.5
    elif depth_search == "relaxed":
        return 0.3
    else:
        return 0.2


@tool(
    name_or_callable="search_knowledge_base",
    description="""Cerca nella knowledge base le informazioni necessarie per rispondere alla domanda dell'utente.
                    Utilizza questo tool quando la risposta richiede informazioni contenute nei documenti.

                    Il parametro "depth_search" determina quanto deve essere restrittiva la ricerca:
                    - strict: utilizza solo risultati con elevata rilevanza.
                    - normal: utilizza risultati con rilevanza normale.
                    - relaxed: utilizza una soglia di rilevanza più bassa per ampliare la ricerca.

                    Valuta la pertinenza e la copertura dei risultati, non soltanto il loro numero.
                    Per una domanda semplice può bastare una singola risorsa rilevante.

                    Effettua al massimo due ricerche per rispondere alla stessa domanda:
                    prima con depth_search="normal" e, soltanto se necessario, una seconda
                    con depth_search="relaxed".
                    Non ripetere ricerche con query uguali o sostanzialmente equivalenti.
                    Se i risultati sono già pertinenti e sufficienti, rispondi senza altre ricerche.
                    Se anche la seconda ricerca non fornisce informazioni sufficienti, dichiara
                    il limite della knowledge base e non inventare informazioni.
                """,
    args_schema=SearchKnowledgeBaseRequest,
    response_format="content_and_artifact",
)
def search_knowledge_base(
    query: NonEmptyString,
    depth_search: SearchKnowledgeBaseSearchMode,
    runtime: ToolRuntime[SearchKnowledgeBaseContext],
) -> SearchKnowledgeBaseResponse:
    resources: DocumentRetrievedChunks = runtime.context.retrieval_service.retrieve(
        query=query,
        score_threshold=depth_get_score_threshold_from_search(depth_search),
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
                    f"id pagina: {resource.page_id}]\n"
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
