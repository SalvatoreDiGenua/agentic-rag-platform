# La lettura di pagina recupera il contesto oltre il singolo passaggio e conserva ciò
# che il modello ha visto.

from time import perf_counter
from uuid import UUID

from langchain.tools import ToolRuntime, tool
from pydantic import BaseModel, Field

from ..context import KnowledgeBaseContext

MAX_PAGE_CHARS = 6000


class ReadPageRequest(BaseModel):
    page_id: str = Field(
        description="L'`id pagina` riportato nei risultati di search_knowledge_base."
    )


@tool(
    name_or_callable="read_page",
    description="""Legge il testo completo di una pagina di un documento.
                    Usalo quando un chunk sembra pertinente ma troncato o privo del contesto
                    necessario per rispondere o per verificare un'informazione.
                    `page_id` è l'`id pagina` mostrato nei risultati di ricerca.
                """,
    args_schema=ReadPageRequest,
)
def read_page(page_id: str, runtime: ToolRuntime[KnowledgeBaseContext]) -> str:
    return read_document_page(page_id, runtime.context)


def read_document_page(page_id: str, context: KnowledgeBaseContext) -> str:
    with context.grounding_lock:
        return _read_document_page(page_id, context)


def _read_document_page(page_id: str, context: KnowledgeBaseContext) -> str:
    if context.grounding_checks:
        return (
            "La fase di verifica è già iniziata: la lettura di nuove pagine "
            "non è consentita. Formula una risposta più breve usando le "
            "informazioni già acquisite e usa il budget di grounding residuo."
        )
    try:
        parsed_id = UUID(page_id.strip())
    except ValueError:
        return f"id pagina non valido: {page_id!r}. Copialo dai risultati di ricerca."

    previous = context.read_page_outputs.get(parsed_id)
    if previous is not None:
        if context.turn_metrics_enabled:
            context.page_reuse_eligible += 1
        if context.tool_reuse_enabled:
            context.page_reuse_hits += 1
            return previous

    started = perf_counter()
    context.page_reads += 1
    try:
        page = context.retrieval_service.get_page(parsed_id)
    finally:
        context.page_read_ms += (perf_counter() - started) * 1000
    if page is None:
        return f"Nessuna pagina trovata con id {page_id}."

    text = page.text
    truncated = len(text) > MAX_PAGE_CHARS
    if truncated:
        text = text[:MAX_PAGE_CHARS]

    # Salva esattamente il testo esposto al modello, compreso l'eventuale troncamento.
    context.register_page(page, text)

    footer = (
        f"\n[... pagina troncata a {MAX_PAGE_CHARS} caratteri ...]" if truncated else ""
    )
    output = (
        f"[Documento: {page.document_name} | pagina n. {page.page_number} | "
        f"id pagina: {page.page_id}]\n{text}{footer}"
    )
    if context.tool_reuse_enabled or context.turn_metrics_enabled:
        context.read_page_outputs[parsed_id] = output
    return output
