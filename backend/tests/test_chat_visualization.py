from uuid import uuid4

from app.models.document import DocumentRetrievedChunk, DocumentVector
from app.repositories.document.repository import DocumentRepository
from app.services.chat import ChatService


def test_document_repository_restores_vector_listing_for_visualization():
    assert "get_all_vector" in DocumentRepository.__abstractmethods__


def test_chat_service_uses_visualization_pipeline_when_enabled():
    retrieved_chunk = DocumentRetrievedChunk(
        document_id=uuid4(),
        document_name="manuale.pdf",
        page_id=uuid4(),
        chunk_id=uuid4(),
        text="Contesto rilevante",
        score=0.91,
    )

    class FakeEmbeddingService:
        def embed(self, text: str) -> list[float]:
            return [0.1, 0.2, 0.3]

    class FakeDocumentRepository:
        def get_all_vector(self):
            return [
                DocumentVector(
                    document_id=uuid4(),
                    document_name="manuale.pdf",
                    page_number=1,
                    chunk_index=0,
                    vector=[0.1, 0.2, 0.3],
                )
            ]

    class FakeVisualizationService:
        def __init__(self):
            self.calls = []

        def create_matrix_with_query(self, document_vectors, query_embedding):
            self.calls.append((document_vectors, query_embedding))
            return [[0.0, 0.0], [1.0, 1.0]]

        def plot(self, coordinates, document_vectors, retrieved_chunks):
            self.calls.append((coordinates, document_vectors, retrieved_chunks))

    class FakeRetrievalService:
        def retrieve(self, query: str, top_k: int, score_threshold: float = 0.5):
            return [retrieved_chunk]

    class FakeLLMService:
        def generate(self, system_prompt: str, user_prompt: str, temperature: float):
            return "Risposta generata"

    visualization_service = FakeVisualizationService()
    service = ChatService(
        retrieval_service=FakeRetrievalService(),
        embedding_service=FakeEmbeddingService(),
        llm_service=FakeLLMService(),
        document_repository=FakeDocumentRepository(),
        visualization_service=visualization_service,
    )

    response = service.chat("domanda", top_k=5, visualize=True)

    assert response.answer == "Risposta generata"
    assert len(visualization_service.calls) >= 2
