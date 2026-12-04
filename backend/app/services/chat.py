# Il flusso di chat diretto costruisce la risposta sui passaggi recuperati e può
# visualizzarne gli embedding.

from .retrieval import RetrievalService
from .llm import LLMService
from ..repositories.document.repository import DocumentRepository
from .embedding_visualization import EmbeddingVisualizationService
from ..models.document import DocumentRetrievedChunks
from ..models.chat import ChatResponse
from ..models.conversation import ConversationMessages
from ..services.embedding import EmbeddingService


class ChatService:
    def __init__(
        self,
        retrieval_service: RetrievalService,
        embedding_service: EmbeddingService,
        llm_service: LLMService,
        document_repository: DocumentRepository,
        visualization_service: EmbeddingVisualizationService,
    ):
        self.retrieval_service = retrieval_service
        self.embedding_service = embedding_service
        self.llm_service = llm_service
        self.document_repository = document_repository
        self.visualization_service = visualization_service

    def __visualize_graph(self, query: str, retrieved_chunks: DocumentRetrievedChunks):
        query_embedding = self.embedding_service.embed(query)
        document_vectors = self.document_repository.get_all_vector()

        coordinates = self.visualization_service.create_matrix_with_query(
            document_vectors=document_vectors,
            query_embedding=query_embedding,
        )

        self.visualization_service.plot(
            coordinates=coordinates,
            document_vectors=document_vectors,
            retrieved_chunks=retrieved_chunks,
        )

    def chat(
        self,
        query: str,
        top_k: int,
        visualize: bool,
        history: ConversationMessages | None = None,
    ) -> ChatResponse:
        resources: DocumentRetrievedChunks = self.retrieval_service.retrieve(
            query=query, top_k=top_k
        )
        if not resources:
            return ChatResponse(
                query=query,
                answer="Tra l'elenco dei documenti che mi hai fornito non ho trovato nessuna informazione sufficiente. Carica qualche altro documento e riprova",
                resources=[],
            )

        if visualize:
            self.__visualize_graph(query, resources)

        system_prompt = """Sei un assistente che risponde alle domande utilizzando
        esclusivamente le informazioni presenti nel contesto fornito.
        La cronologia della conversazione serve solo a comprendere il riferimento
        della domanda corrente, ma non deve essere usata come fonte di conoscenza.
        Se il contesto non contiene informazioni sufficienti,
        dichiara di non avere informazioni sufficienti.
        Rispondi nella stessa lingua della domanda.
        """

        history_text = "\n".join(
            f"{message.role}: {message.content}" for message in (history or [])
        )

        context = "\n\n".join(
            f"[Documento: {chunk.document_name} | "
            f"id pagina: {chunk.page_id} | "
            f"score di similarità: {chunk.score:.3f}]\n"
            f"{chunk.text}"
            for chunk in resources
        )

        user_prompt = f"""Cronologia della conversazione:
        {history_text or "(nessun messaggio precedente)"}

        Contesto recuperato dalla knowledge base:
        {context}

        Domanda corrente:
        {query}
        """

        answer = self.llm_service.generate(
            system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.3
        )
        return ChatResponse(query=query, answer=answer, resources=resources)
