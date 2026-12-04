# Il grafico deve evidenziare i risultati in base all'identificativo del chunk, anche
# quando i candidati hanno gli stessi vettori o metadati.

from uuid import uuid4

import numpy as np
from matplotlib.axes import Axes

from app.models.document import DocumentRetrievedChunk, DocumentVector
from app.repositories.document.repository import DocumentRepository
from app.services.chat import ChatService
from app.services.embedding_visualization import EmbeddingVisualizationService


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


def test_plot_highlights_only_the_retrieved_chunk_with_the_same_id(
    monkeypatch, tmp_path
):
    retrieved = DocumentRetrievedChunk(
        document_id=uuid4(),
        document_name="manuale.pdf",
        page_id=uuid4(),
        chunk_id=uuid4(),
        text="Contesto rilevante",
        score=0.91,
    )
    vectors = [
        DocumentVector(
            document_id=document_id,
            document_name=retrieved.document_name,
            page_number=1,
            chunk_index=0,
            vector=[0.1, 0.2],
            **ids,
        )
        for document_id, ids in (
            (uuid4(), {"chunk_id": uuid4()}),
            (retrieved.document_id, {"chunk_id": retrieved.chunk_id}),
            (retrieved.document_id, {}),
        )
    ]
    original_plot = Axes.plot
    links = []

    def record_plot(axes, *args, **kwargs):
        if kwargs.get("linestyle") == "--":
            links.append(args[:2])
        return original_plot(axes, *args, **kwargs)

    monkeypatch.setattr(Axes, "plot", record_plot)
    monkeypatch.chdir(tmp_path)
    png = EmbeddingVisualizationService().plot(
        np.array([[1.0, 1.0], [2.0, 2.0], [3.0, 3.0], [0.0, 0.0]]),
        vectors,
        [retrieved],
    )

    assert links == [([0.0, 2.0], [0.0, 2.0])]
    assert png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_projection_handles_empty_corpus_and_one_dimensional_vectors():
    service = EmbeddingVisualizationService()
    assert service.create_matrix([]).shape == (0, 2)
    np.testing.assert_array_equal(
        service.create_matrix_with_query([], [3.0]), [[0.0, 0.0]]
    )
    vector = DocumentVector(
        document_id=uuid4(),
        document_name="manuale.pdf",
        page_number=1,
        chunk_index=0,
        vector=[1.0],
    )
    np.testing.assert_array_equal(
        service.create_matrix_with_query([vector], [3.0]), [[-1.0, 0.0], [1.0, 0.0]]
    )
