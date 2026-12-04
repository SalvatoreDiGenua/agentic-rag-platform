# L'elenco dei documenti è letto dal servizio di recupero, che applica il perimetro
# documentale del turno.

from langchain.tools import ToolRuntime, tool

from ...models.document import DocumentSummaries
from ..context import KnowledgeBaseContext


@tool(
    name_or_callable="list_documents",
    description="""Elenca i documenti presenti nella knowledge base (nome e numero di pagine).
                    Usalo quando l'utente chiede quali documenti sono disponibili, oppure per
                    capire se la knowledge base può contenere l'argomento prima di cercare
                    (ad esempio quando una domanda cita un documento per nome).
                """,
)
def list_documents(runtime: ToolRuntime[KnowledgeBaseContext]) -> str:
    return format_document_catalog(runtime.context.retrieval_service.list_documents())


def format_document_catalog(
    documents: DocumentSummaries, *, english: bool = False
) -> str:
    if english:
        if not documents:
            return "There are no documents in the knowledge base."
        return "Documents in the knowledge base:\n" + "\n".join(
            f"- {document.name} ({document.page_count} pages)" for document in documents
        )

    if not documents:
        return "La knowledge base è vuota: non ci sono documenti caricati."

    return "Documenti nella knowledge base:\n" + "\n".join(
        f"- {document.name} ({document.page_count} pagine)" for document in documents
    )
