from langchain.tools import tool, ToolRuntime
from pydantic import BaseModel
from typing import Literal
from ...models.document import DocumentRetrievedChunk, DocumentRetrievedChunks
from ...models.types import NonEmptyString
from ...services.chunk_utils import deduplicate_chunks
from ..context import KnowledgeBaseContext

SearchKnowledgeBaseSearchMode = Literal["strict", "normal", "relaxed"]


class SearchKnowledgeConfig(BaseModel):
    score_threshold: float
    top_k: int


class SearchKnowledgeBaseRequest(BaseModel):
    query: NonEmptyString
    depth_search: SearchKnowledgeBaseSearchMode


type SearchKnowledgeBaseResponse = tuple[str, DocumentRetrievedChunks]


def get_search_config(
    depth_search: SearchKnowledgeBaseSearchMode,
) -> SearchKnowledgeConfig:
    if depth_search == "strict":
        return SearchKnowledgeConfig(score_threshold=0.7, top_k=5)

    if depth_search == "normal":
        return SearchKnowledgeConfig(score_threshold=0.5, top_k=10)

    if depth_search == "relaxed":
        return SearchKnowledgeConfig(score_threshold=0.3, top_k=15)

    raise ValueError(f"depth_search non valido: {depth_search!r}")


def format_chunk(chunk: DocumentRetrievedChunk) -> str:
    # Il chunk_id è ciò che l'LLM passerà ai tool di validazione.
    return (
        f"[chunk_id: {chunk.chunk_id} | "
        f"Documento: {chunk.document_name} | "
        f"id pagina: {chunk.page_id} | "
        f"score di similarità: {chunk.score:.3f}]\n"
        f"{chunk.text}"
    )


@tool(
    name_or_callable="search_knowledge_base",
    description="""Cerca nella knowledge base le informazioni necessarie per rispondere alla domanda dell'utente.
                    Utilizza questo tool quando la risposta richiede informazioni contenute nei documenti.
                    Ogni risultato riporta un `chunk_id`: servirà ai tool di validazione
                    (`grade_retrieved_chunks`, `check_answer_grounding`).

                    Scegli "depth_search" in base alla necessità:
                    - strict: soglia più alta; privilegia la precisione quando serve un'evidenza
                      puntuale o quando i risultati precedenti erano pertinenti ma poco specifici.
                    - normal: soglia predefinita per le normali domande informative.
                    - relaxed: soglia più bassa; amplia il recupero quando mancano risultati o
                      informazioni per coprire aspetti importanti della domanda.

                    I chunk quasi identici vengono rimossi e quelli già restituiti da una
                    ricerca precedente non vengono ripetuti.
                    Non ripetere query identiche o semanticamente equivalenti: ogni nuova ricerca
                    deve avere uno scopo distinto (più precisione, oppure aspetti mancanti).
                    Se le informazioni restano insufficienti, dichiara il limite della knowledge
                    base e non inventare informazioni.
                """,
    args_schema=SearchKnowledgeBaseRequest,
    response_format="content_and_artifact",
)
def search_knowledge_base(
    query: NonEmptyString,
    depth_search: SearchKnowledgeBaseSearchMode,
    runtime: ToolRuntime[KnowledgeBaseContext],
) -> SearchKnowledgeBaseResponse:
    context = runtime.context
    search_config = get_search_config(depth_search)

    retrieved: DocumentRetrievedChunks = context.retrieval_service.retrieve(
        query=query,
        score_threshold=search_config.score_threshold,
        top_k=search_config.top_k,
        rerank=True,
    )
    resources = deduplicate_chunks(retrieved)
    new_resources, already_seen = context.register(resources)

    if not resources:
        content = (
            "Nessun risultato sufficientemente rilevante è stato trovato nella "
            f'knowledge base con depth_search="{depth_search}".'
        )
    elif not new_resources:
        content = (
            f"La ricerca ha restituito solo chunk già visti in precedenza "
            f"({already_seen}). Non ci sono informazioni nuove: cambia query o "
            f"depth_search, oppure rispondi con ciò che hai."
        )
    else:
        content = "\n\n".join(format_chunk(resource) for resource in new_resources)
        if already_seen:
            content += (
                f"\n\n(Omessi {already_seen} chunk già restituiti in precedenza.)"
            )

    return content, new_resources
