from langchain.tools import tool, ToolRuntime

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
    documents = runtime.context.retrieval_service.list_documents()
    if not documents:
        return "La knowledge base è vuota: non ci sono documenti caricati."

    return "Documenti nella knowledge base:\n" + "\n".join(
        f"- {document.name} ({document.page_count} pagine)" for document in documents
    )
