from .retrieval import RetrievalService
from .llm import LLMService
from ..models.document import DocumentRetrievedChunks
from ..models.chat import ChatResponse


class ChatService:
    def __init__(self, retrieval_service: RetrievalService, llm_service: LLMService):
        self.retrieval_service = retrieval_service
        self.llm_service = llm_service

    def chat(self, query: str, top_k: int) -> ChatResponse:
        resources: DocumentRetrievedChunks = self.retrieval_service.retrieve(
            query=query, top_k=top_k
        )
        if not resources:
            return ChatResponse(
                query=query,
                answer="Tra l'elenco dei documenti che mi hai fornito non ho trovato nessuna informazione sufficiente. Carica qualche altro documento e riprova",
                resources=[],
            )

        system_prompt = """Sei un assistente che risponde alle domande utilizzando
        esclusivamente le informazioni presenti nel contesto fornito.
        Se il contesto non contiene informazioni sufficienti,
        dichiara di non avere informazioni sufficienti.
        """
        context = "\n\n".join(
            f"[Documento: {chunk.document_name}, pagina: {chunk.page_number}]\n{chunk.text}"
            for chunk in resources
        )
        user_prompt = f"""Contesto:
        {context}
        Domanda:
        {query}
        """
        answer = self.llm_service.generate(
            system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.5
        )
        return ChatResponse(query=query, answer=answer, resources=resources)
